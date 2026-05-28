"""Extract company names from search results and directory pages using LLM."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import requests

from config import LLM_MODEL, LLM_MAX_TOKENS, LLM_TEMPERATURE, OPENAI_API_KEY
from cache import cache_get, cache_set, make_key, TTL_LLM

logger = logging.getLogger(__name__)


# ── LLM extraction ────────────────────────────────────────────────────────

def _call_openai(system: str, user: str) -> str | None:
    if not OPENAI_API_KEY:
        logger.error("OPENAI_API_KEY not set")
        return None
    try:
        resp = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
            json={
                "model": LLM_MODEL,
                "temperature": LLM_TEMPERATURE,
                "max_tokens": LLM_MAX_TOKENS,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"OpenAI call failed: {e}")
        return None


def generate_ddg_queries(country: str) -> list[str]:
    """Ask GPT-4o-mini to generate highly targeted DDG search queries for pharma importers/distributors."""
    cache_key = make_key("ddg_queries", country.lower())
    cached = cache_get(cache_key)
    if cached is not None:
        logger.info(f"  Using cached DDG queries for {country} ({len(cached)} queries)")
        return cached

    system = (
        "You are a B2B market research specialist with deep knowledge of pharmaceutical trade in Southeast Asia. "
        "Your job is to generate DuckDuckGo search queries that will surface REAL company names — "
        "actual pharmaceutical importers and distributors operating in the target country. "
        "Queries must be specific enough to return pages listing actual company names, not generic articles."
    )
    user = f"""Generate 60 highly targeted DuckDuckGo search queries to find pharmaceutical API/drug importers and distributors in {country}.

Focus on queries that will return pages containing ACTUAL COMPANY NAMES such as:
- Company directories and lists
- LinkedIn company pages
- Industry association member lists
- Trade data / customs import records
- Government registered importer lists
- B2B marketplace listings
- News articles mentioning specific companies
- Company profile pages

Cover these angles:
1. Direct company list queries (e.g. "list of pharmaceutical importers {country}")
2. Specific product types: API, bulk drugs, finished dosage forms, OTC, generics, vaccines, medical devices
3. Local language queries in Vietnamese
4. Regulatory/licensed importers (Ministry of Health, DAV registration)
5. Trade data sources (import records, customs data)
6. B2B directories: Kompass, Europages, Yellow Pages Vietnam, VPA, TradeIndia
7. LinkedIn company searches
8. Specific known large importers + "similar companies" angle
9. Hospital/clinic pharmaceutical supplier queries
10. Multinational pharma with Vietnam distributor queries

Return ONLY a JSON array of query strings. No explanations. No numbering. Just the array."""

    raw = _call_openai(system, user)
    if not raw:
        return []

    try:
        clean = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
        queries = json.loads(clean)
        if isinstance(queries, list):
            result = [q.strip() for q in queries if isinstance(q, str) and q.strip()]
            cache_set(cache_key, result, TTL_LLM)
            logger.info(f"  LLM generated {len(result)} DDG queries for {country}")
            return result
    except json.JSONDecodeError:
        logger.warning("Failed to parse LLM query list as JSON")
    return []


def extract_company_names_llm(text: str, country: str, segment: str) -> list[str]:
    """Extract pharma importer/distributor company names from raw text using GPT-4o-mini."""
    cache_key = make_key("extract_names", text[:200], country, segment)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    system = (
        "You are a B2B data extraction specialist. Extract ONLY company names from the provided text. "
        "Focus on pharmaceutical importers, drug distributors, API importers, and medicine wholesalers "
        f"in {country}. Return a JSON array of strings — company names only. "
        "If a name appears multiple times, include it once. Do NOT include individuals, government agencies, "
        "or unrelated businesses. If no relevant companies found, return []."
    )
    user = (
        f"Extract {country} {segment} company names from this text. "
        f"Return only a JSON array of company names.\n\n---\n{text[:12000]}\n---"
    )

    raw = _call_openai(system, user)
    if not raw:
        return []

    # Parse JSON from response
    try:
        # Strip markdown code fences if present
        clean = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
        names = json.loads(clean)
        if isinstance(names, list):
            result = [n.strip() for n in names if isinstance(n, str) and n.strip()]
            cache_set(cache_key, result, TTL_LLM)
            return result
    except json.JSONDecodeError:
        # Fallback: extract quoted strings
        result = re.findall(r'"([^"]{5,80})"', raw)
        result = [n.strip() for n in result if n.strip()]
        cache_set(cache_key, result, TTL_LLM)
        return result

    return []


def heuristic_company_names(text: str) -> list[str]:
    """Fast heuristic extraction: lines/fragments that look like company names."""
    candidates: list[str] = []

    # Patterns common in pharma/trading company names
    patterns = [
        r"\b([A-Z][a-zA-Z\s&\-\.]{3,50}(?:Pharma|Pharmaceutical|Drug|Medicine|Medical|API|Chemical|Trading|Distribution|Imports?|Exports?|Wholesale|Healthcare|Biotech|Life\s*Sciences)[a-zA-Z\s\.,]*(?:Ltd|LLC|Pte|Co|Corp|Inc|Sdn|PT|CV|GmbH)?\.?)\b",
        r"\b(PT\s+[A-Z][a-zA-Z\s&\-\.]{3,60})\b",       # Indonesian PT companies
        r"\b([A-Z][a-zA-Z\s&\-\.]{3,60}\s+(?:Ltd|LLC|Pte|Co\.|Corp|Inc|Sdn\.?\s*Bhd\.?))\b",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text):
            name = m.group(1).strip().rstrip(".,")
            if 5 < len(name) < 100 and name not in candidates:
                candidates.append(name)

    return candidates[:50]


def deduplicate_companies(names: list[str]) -> list[str]:
    """Remove near-duplicates (same normalized name)."""
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        key = re.sub(r"\s+", " ", name.lower().strip())
        key = re.sub(r"\b(ltd|llc|pte|co|corp|inc|sdn|bhd|pt|cv|pvt)\b\.?", "", key).strip()
        if key not in seen and len(key) > 3:
            seen.add(key)
            result.append(name)
    return result


def enrich_company_profile_llm(
    company_name: str,
    country: str,
    website_text: str = "",
    search_snippets: list[str] | None = None,
) -> dict[str, Any]:
    """Use GPT-4o-mini to extract structured profile from whatever text we have."""
    cache_key = make_key("company_profile", company_name.lower(), country)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    context_parts: list[str] = []
    if website_text:
        context_parts.append(f"Website content:\n{website_text[:3000]}")
    if search_snippets:
        context_parts.append("Search snippets:\n" + "\n".join(search_snippets[:5]))

    context = "\n\n".join(context_parts) if context_parts else "No additional context available."

    system = (
        "You are a B2B researcher specializing in pharmaceutical distribution and import. "
        "Extract structured information about the company and return valid JSON only."
    )
    user = f"""Extract the following for "{company_name}" (operating in {country}).
Return ONLY a JSON object with these keys (use null for unknown fields):
{{
  "company_name": "official/full name",
  "website": "URL if found",
  "country": "{country}",
  "city": "city/HQ location",
  "business_type": "importer/distributor/wholesaler/manufacturer/trader/other",
  "specialization": "API / finished drug / OTC / branded generics / vaccines / etc.",
  "products_imported": ["list of product types or drug categories"],
  "key_markets": ["countries or regions they supply to"],
  "founded": "year if known",
  "employee_range": "1-10 / 10-50 / 50-200 / 200+ if known",
  "regulatory_status": "import license info, BPOM/DAV registration if mentioned",
  "contacts": [{{"name": null, "title": null, "email": null, "phone": null}}],
  "linkedin_url": "LinkedIn company page if found",
  "source_notes": "brief note on where this info came from"
}}

Context:
{context}"""

    raw = _call_openai(system, user)
    if not raw:
        return {"company_name": company_name, "country": country}

    try:
        clean = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
        profile = json.loads(clean)
        cache_set(cache_key, profile, TTL_LLM)
        return profile
    except json.JSONDecodeError:
        logger.warning(f"Profile JSON parse failed for {company_name}")
        return {"company_name": company_name, "country": country, "raw_response": raw}
