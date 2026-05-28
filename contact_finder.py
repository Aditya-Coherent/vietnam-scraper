"""Find decision-maker contacts for pharma companies.
Mirrors the waterfall in sales-agent-draft/backend/enrichment/company_finder.py:
  Step 1 — Hunter domain-search (primary)
  Step 2 — Apollo free people search (fallback)
  Step 3 — Hunter email-finder (fill gaps)
"""
from __future__ import annotations

import logging
import re
from typing import Any

import requests

from config import HUNTER_API_KEY, APOLLO_API_KEY
from cache import cache_get, cache_set, make_key, TTL_CONTACT

logger = logging.getLogger(__name__)

PHARMA_ROLES = [
    # Purchasing / procurement
    "procurement manager", "purchasing manager", "sourcing manager",
    "chief procurement officer", "head of procurement",
    # Import / regulatory
    "import manager", "regulatory affairs manager", "regulatory director",
    "import & export manager", "trade compliance manager",
    # Business development / sales
    "business development manager", "country manager", "general manager",
    "managing director", "CEO", "director",
    # Supply chain
    "supply chain manager", "logistics manager",
]


def _guess_domain(company_name: str) -> str | None:
    """Very rough domain guess — used as a last resort."""
    slug = re.sub(r"[^a-z0-9]+", "", company_name.lower())
    if 3 < len(slug) < 40:
        return f"{slug}.com"
    return None


# ── Step 1: Hunter domain-search ──────────────────────────────────────────

def hunter_domain_search(domain: str, max_n: int = 10) -> list[dict]:
    if not HUNTER_API_KEY:
        logger.debug("HUNTER_API_KEY not set, skipping Hunter domain search")
        return []
    effective = min(max_n, 10)
    key = make_key("hunter_domain", domain.lower(), effective)
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        resp = requests.get(
            "https://api.hunter.io/v2/domain-search",
            params={"domain": domain, "limit": effective, "api_key": HUNTER_API_KEY},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        emails_raw = data.get("data", {}).get("emails", [])
        contacts = []
        for e in emails_raw:
            if (e.get("confidence") or 0) < 50:
                continue
            contacts.append({
                "name": f"{e.get('first_name', '')} {e.get('last_name', '')}".strip() or None,
                "title": e.get("position") or "",
                "email": e.get("value") or "",
                "email_confidence": e.get("confidence") or 50,
                "linkedin_url": e.get("linkedin") or "",
                "verified": True,
                "source": "hunter_domain",
            })
        ttl = TTL_CONTACT if contacts else 3600
        cache_set(key, contacts, ttl)
        return contacts
    except Exception as e:
        logger.warning(f"Hunter domain search failed for {domain}: {e}")
        return []


# ── Step 2: Apollo free people search ────────────────────────────────────

def apollo_people_search(company_name: str, max_n: int = 8) -> list[dict]:
    if not APOLLO_API_KEY:
        logger.debug("APOLLO_API_KEY not set, skipping Apollo search")
        return []
    key = make_key("apollo_people", company_name.lower(), max_n)
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        resp = requests.post(
            "https://api.apollo.io/api/v1/mixed_people/api_search",
            headers={"Cache-Control": "no-cache", "Content-Type": "application/json",
                     "X-Api-Key": APOLLO_API_KEY},
            json={
                "q_organization_name": company_name,
                "per_page": max_n + 3,
                "page": 1,
                "person_seniorities": ["c_suite", "vp", "director", "manager"],
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        people_raw = data.get("people", [])
        contacts = []
        for p in people_raw:
            status = p.get("email_status") or ""
            confidence = {"verified": 95, "likely_to_engage": 85}.get(status, 60)
            contacts.append({
                "name": p.get("name") or "",
                "title": p.get("title") or "",
                "email": p.get("email") or "",
                "email_confidence": confidence,
                "linkedin_url": p.get("linkedin_url") or "",
                "verified": status == "verified",
                "apollo_id": p.get("id") or "",
                "source": "apollo",
            })
        if contacts:
            cache_set(key, contacts, TTL_CONTACT)
        return contacts
    except Exception as e:
        logger.warning(f"Apollo search failed for {company_name}: {e}")
        return []


# ── Step 3: Hunter email-finder (fill gaps) ───────────────────────────────

def hunter_find_email(first_name: str, last_name: str, domain: str) -> str:
    if not HUNTER_API_KEY or not domain:
        return ""
    key = make_key("hunter_find", first_name.lower(), last_name.lower(), domain.lower())
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        resp = requests.get(
            "https://api.hunter.io/v2/email-finder",
            params={
                "first_name": first_name, "last_name": last_name,
                "domain": domain, "api_key": HUNTER_API_KEY,
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json().get("data", {})
        email = data.get("email") or ""
        if (data.get("score") or 0) < 50:
            email = ""
        cache_set(key, email, TTL_CONTACT)
        return email
    except Exception as e:
        logger.debug(f"Hunter email-finder failed: {e}")
        return ""


# ── Main waterfall ─────────────────────────────────────────────────────────

def find_contacts(
    company_name: str,
    domain: str | None = None,
    max_n: int = 10,
) -> list[dict[str, Any]]:
    """Full waterfall: Hunter domain → Apollo people → Hunter email-finder."""
    if not domain:
        domain = _guess_domain(company_name)

    contacts: list[dict] = []

    # Step 1: Hunter domain search
    if domain:
        contacts = hunter_domain_search(domain, max_n=max_n)
        logger.info(f"  Hunter domain ({domain}): {len(contacts)} contacts")

    # Step 2: Apollo fallback
    if len(contacts) < 3:
        apollo = apollo_people_search(company_name, max_n=max_n)
        logger.info(f"  Apollo ({company_name}): {len(apollo)} contacts")
        # Merge — prefer Hunter contacts
        existing_emails = {c["email"] for c in contacts if c.get("email")}
        for c in apollo:
            if c.get("email") not in existing_emails:
                contacts.append(c)
                if c.get("email"):
                    existing_emails.add(c["email"])

    # Step 3: Fill missing emails via Hunter email-finder
    if domain:
        for c in contacts:
            if not c.get("email") and c.get("name"):
                parts = c["name"].split()
                if len(parts) >= 2:
                    email = hunter_find_email(parts[0], parts[-1], domain)
                    if email:
                        c["email"] = email
                        c["email_confidence"] = 70

    return contacts[:max_n]
