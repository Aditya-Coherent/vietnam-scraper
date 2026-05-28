"""HTTP helpers — same waterfall pattern used in smart_crawl.py."""
from __future__ import annotations

import logging
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def simple_get(url: str, timeout: int = 15, retries: int = 2) -> str | None:
    """Fetch a URL and return text content. Returns None on failure."""
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
            if resp.status_code == 200:
                return resp.text
            logger.debug(f"HTTP {resp.status_code} for {url}")
            return None
        except requests.RequestException as e:
            logger.debug(f"Attempt {attempt+1} failed for {url}: {e}")
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    return None


def scrapling_get(url: str, timeout: int = 20) -> str | None:
    """Try scrapling (curl_cffi TLS fingerprint) for Cloudflare-protected sites."""
    try:
        from scrapling.fetchers import StealthyFetcher
        page = StealthyFetcher.fetch(url, headless=True, network_idle=True)
        return page.html_content if page else None
    except Exception as e:
        logger.debug(f"scrapling failed for {url}: {e}")
        return None


def fetch_with_fallback(url: str) -> str | None:
    """Try simple requests first; fall back to scrapling for bot-protected sites."""
    html = simple_get(url)
    if html and len(html) > 500:
        return html
    logger.debug(f"Simple fetch thin/failed for {url}, trying scrapling")
    return scrapling_get(url)


def ddg_search(query: str, max_results: int = 10) -> list[dict]:
    """DuckDuckGo text search via ddgs library."""
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        return results  # [{title, href, body}, ...]
    except Exception as e:
        logger.warning(f"DDG search failed for '{query}': {e}")
        return []


def tavily_search(
    query: str,
    api_key: str,
    max_results: int = 10,
    country: str | None = None,
    search_depth: str = "basic",
) -> list[dict]:
    """Tavily search — same parameters as existing cache.py integration."""
    try:
        payload: dict[str, Any] = {
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": search_depth,
            "include_raw_content": False,
        }
        if country:
            payload["country"] = country

        resp = requests.post(
            "https://api.tavily.com/search",
            json=payload,
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("results", [])
    except Exception as e:
        logger.warning(f"Tavily search failed for '{query}': {e}")
        return []
