"""Scrape individual company websites to enrich profiles.
Mirrors the smart_crawl.py approach: fetch homepage → extract structured data via LLM.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any

from bs4 import BeautifulSoup

from cache import cache_get, cache_set, make_key, TTL_SEARCH
from http_utils import fetch_with_fallback, ddg_search
from company_extractor import enrich_company_profile_llm

logger = logging.getLogger(__name__)

_SKIP_DOMAINS = {
    "linkedin.com", "facebook.com", "twitter.com", "youtube.com",
    "google.com", "wikipedia.org", "amazon.com",
}


def _clean_html(html: str) -> str:
    """Extract readable text from HTML, drop nav/footer/scripts."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
        tag.decompose()
    # Try to get main content
    for selector in ["main", "article", "[role='main']", ".content", "#content", "body"]:
        el = soup.select_one(selector)
        if el:
            return el.get_text(separator="\n", strip=True)
    return soup.get_text(separator="\n", strip=True)


def find_company_website(company_name: str, country: str) -> str | None:
    """Find a company's website via DuckDuckGo search."""
    key = make_key("website_lookup", company_name.lower(), country)
    cached = cache_get(key)
    if cached is not None:
        return cached

    query = f'"{company_name}" {country} official site pharmaceutical'
    results = ddg_search(query, max_results=5)
    time.sleep(0.5)

    for r in results:
        url = r.get("href", "")
        if not url:
            continue
        domain = re.sub(r"https?://(?:www\.)?", "", url).split("/")[0].lower()
        if any(skip in domain for skip in _SKIP_DOMAINS):
            continue
        # Prefer .com or country-specific TLD
        if any(tld in domain for tld in [".com", ".vn", ".id", ".co"]):
            cache_set(key, url, TTL_SEARCH)
            return url

    # Second try: simpler query
    results2 = ddg_search(f"{company_name} {country} pharmaceutical distributor website", max_results=5)
    for r in results2:
        url = r.get("href", "")
        if url:
            domain = re.sub(r"https?://(?:www\.)?", "", url).split("/")[0].lower()
            if not any(skip in domain for skip in _SKIP_DOMAINS):
                cache_set(key, url, TTL_SEARCH)
                return url

    return None


def extract_domain_from_url(url: str) -> str | None:
    if not url:
        return None
    m = re.search(r"https?://(?:www\.)?([^/]+)", url)
    return m.group(1).lower() if m else None


def scrape_company_website(
    company_name: str,
    website_url: str | None,
    country: str,
) -> dict[str, Any]:
    """Fetch company website and extract structured profile data."""
    website_text = ""
    search_snippets: list[str] = []
    actual_url = website_url

    # Try to fetch the website
    if actual_url:
        key = make_key("page_text", actual_url)
        cached = cache_get(key)
        if cached is not None:
            website_text = cached
        else:
            html = fetch_with_fallback(actual_url)
            if html:
                website_text = _clean_html(html)[:6000]
                cache_set(key, website_text, TTL_SEARCH)

    # Always run DuckDuckGo search snippets for context
    snip_key = make_key("snippets", company_name.lower(), country)
    cached_snips = cache_get(snip_key)
    if cached_snips is not None:
        search_snippets = cached_snips
    else:
        results = ddg_search(f"{company_name} {country} pharmaceutical importer distributor", max_results=5)
        search_snippets = [f"{r.get('title','')} — {r.get('body','')}" for r in results]
        cache_set(snip_key, search_snippets, TTL_SEARCH)
        time.sleep(0.5)

    # Extract profile via LLM
    profile = enrich_company_profile_llm(
        company_name=company_name,
        country=country,
        website_text=website_text,
        search_snippets=search_snippets,
    )

    # Attach website info
    if actual_url and not profile.get("website"):
        profile["website"] = actual_url
    if not profile.get("domain") and actual_url:
        profile["domain"] = extract_domain_from_url(actual_url)

    return profile
