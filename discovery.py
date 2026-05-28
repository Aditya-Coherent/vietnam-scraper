"""Discover pharma API/drug importers and distributors in Vietnam.

Pipeline:
  1. DuckDuckGo — extensive query set, all text batched per source group
  2. Yellow Pages Vietnam scraping
  3. B2B directories (Kompass, Europages, TradeIndia-style)
  4. Single LLM call per source group to extract company names
  5. Stream every discovered company to JSON as it's found
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

import requests
from bs4 import BeautifulSoup

from config import PHARMA_DIRECTORIES, OUTPUT_DIR
from cache import cache_get, cache_set, make_key, TTL_SEARCH
from http_utils import simple_get, fetch_with_fallback, ddg_search
from company_extractor import extract_company_names_llm, heuristic_company_names, deduplicate_companies, generate_ddg_queries

logger = logging.getLogger(__name__)

# ── DDG query templates — Vietnam focused ─────────────────────────────────
DDG_QUERIES_VIETNAM = [
    # Core importer/distributor
    "pharmaceutical importer companies Vietnam list",
    "drug importer companies Vietnam",
    "API importer active pharmaceutical ingredient Vietnam company",
    "bulk drug importer Vietnam company",
    "medicine distributor Vietnam company list",
    "pharma wholesale distributor Vietnam",
    "pharmaceutical wholesaler Vietnam company",
    "pharmaceutical trading company Vietnam",
    "medicine import export company Vietnam",
    "drug distributor Vietnam company",

    # Product-specific
    "generic drug importer Vietnam company",
    "OTC medicine distributor Vietnam",
    "branded pharmaceutical distributor Vietnam",
    "vaccine importer distributor Vietnam",
    "API chemical pharmaceutical importer Vietnam",
    "finished dosage form importer Vietnam",
    "pharmaceutical raw material importer Vietnam",
    "nutraceutical supplement importer Vietnam",

    # Market/trade angle
    "top pharmaceutical companies Vietnam importers distributors",
    "leading pharma distributors Vietnam",
    "largest drug importers Vietnam",
    "pharmaceutical supply chain companies Vietnam",
    "pharma B2B companies Vietnam importer distributor",
    "Vietnam pharmaceutical market companies list 2024",
    "Vietnam drug import companies 2023 2024",

    # Regulatory / licensed
    "Vietnam pharmaceutical import license company",
    "DAV approved drug importer Vietnam",
    "Vietnam Ministry of Health pharmaceutical importer",
    "Vietnam pharmaceutical import permit company list",
    "Vietnam registered pharmaceutical importer",

    # Directory / LinkedIn angle
    "pharmaceutical importer Vietnam site:linkedin.com",
    "drug distributor Vietnam site:linkedin.com",
    "pharma company Vietnam site:kompass.com",
    "pharmaceutical Vietnam site:europages.com",
    "pharmaceutical distributor Vietnam site:yellowpages.com.vn",

    # Trade news (surfaces real company names)
    "Vietnam pharmaceutical import trade company news",
    "Vietnam pharma company drug import 2024",
    "Vietnam medicine importer news company name",
    "Vietnam pharmaceutical distributor company profile",

    # Local language queries
    "cong ty nhap khau duoc pham Viet Nam",
    "nha phan phoi duoc pham Viet Nam cong ty",
    "cong ty duoc pham nhap khau thuoc Viet Nam",
    "doanh nghiep kinh doanh duoc pham nhap khau",
    "cong ty phan phoi thuoc Viet Nam",

    # Specific company type queries
    "Vietnam pharmaceutical 3PL logistics importer",
    "Vietnam hospital pharmaceutical supplier company",
    "Vietnam retail pharmacy chain supplier importer",
    "Vietnam pharmaceutical joint venture importer",
    "foreign pharmaceutical company Vietnam distributor",
    "multinational pharma distributor Vietnam",
]


# ── Yellow Pages Vietnam scraping ─────────────────────────────────────────

YP_VIETNAM_URLS = [
    "https://www.yellowpages.com.vn/list/nganh/pharmaceutical-products",
    "https://www.yellowpages.com.vn/list/nganh/drug-distributor",
    "https://www.yellowpages.com.vn/list/nganh/medicine",
    "https://www.yellowpages.com.vn/list/nganh/pharmaceutical",
    "https://www.yellowpages.vn/tim-kiem/cong-ty-duoc-pham",
    "https://www.yellowpages.vn/tim-kiem/nha-phan-phoi-thuoc",
    "https://www.yellowpages.vn/tim-kiem/nhap-khau-duoc-pham",
    "https://ipages.vn/cong-ty-duoc-pham/",
    "https://ipages.vn/nha-phan-phoi-thuoc/",
]

VIETNAM_B2B_URLS = [
    "https://www.kompass.com/s/pharmaceutical/vietnam/",
    "https://www.europages.co.uk/companies/vn/pharmaceutical.html",
    "https://vietnam.tradeford.com/products/Pharmaceutical-Products/",
    "https://www.tradeindia.com/search/?text=pharmaceutical+importer+vietnam",
    "https://en.vietnamtrade.gov.vn/",
    "https://www.made-in-vietnam.com/pharmaceutical/",
    "https://www.vietrade.gov.vn/en/",
    "https://vpa.org.vn/",  # Vietnam Pharmaceutical Association
]


# ── Streaming JSON writer ──────────────────────────────────────────────────

class StreamingJSONWriter:
    """Appends discovered companies to a JSON file as they are found."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.seen: set[str] = set()
        self.count = 0
        # Write opening bracket
        path.write_text("[\n", encoding="utf-8")

    def add(self, name: str, source: str) -> bool:
        key = re.sub(r"\s+", " ", name.lower().strip())
        key = re.sub(r"\b(ltd|llc|pte|co|corp|inc|sdn|bhd|pt|cv|pvt|jsc|vina)\b\.?", "", key).strip()
        if not key or len(key) < 4 or key in self.seen:
            return False
        self.seen.add(key)
        self.count += 1
        entry = {
            "id": self.count,
            "company_name": name.strip(),
            "country": "Vietnam",
            "type": "pharmaceutical importer/distributor",
            "source": source,
            "discovered_at": datetime.utcnow().isoformat() + "Z",
        }
        with open(self.path, "a", encoding="utf-8") as f:
            if self.count > 1:
                f.write(",\n")
            f.write(json.dumps(entry, ensure_ascii=False))
        return True

    def close(self) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("\n]\n")
        logger.info(f"JSON saved: {self.path} ({self.count} companies)")


# ── DDG collection ────────────────────────────────────────────────────────

def _run_ddg_queries(country: str, writer: StreamingJSONWriter) -> str:
    """Generate queries via LLM, run DDG, batch all text. Return full text blob."""
    logger.info("  Asking LLM to generate targeted search queries...")
    queries = generate_ddg_queries(country)
    if not queries:
        logger.warning("  LLM query generation failed — using built-in fallback list")
        queries = DDG_QUERIES_VIETNAM

    all_text: list[str] = []
    total = len(queries)
    logger.info(f"  Running {total} DDG queries...")

    for i, query in enumerate(queries, 1):
        logger.info(f"  DDG [{i}/{total}] {query}")
        results = ddg_search(query, max_results=10)
        for r in results:
            snippet = f"{r.get('title', '')} {r.get('body', '')}"
            all_text.append(snippet)
        time.sleep(0.8)

    return "\n".join(all_text)


# ── Directory / Yellow Pages scraping ────────────────────────────────────

def _scrape_page(url: str) -> str:
    """Fetch a URL and return cleaned plain text."""
    html = fetch_with_fallback(url)
    if not html or len(html) < 300:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "head"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)


def _scrape_sources(urls: list[str], source_label: str, writer: StreamingJSONWriter) -> str:
    """Scrape a list of URLs, stream heuristic names, return combined text."""
    all_text: list[str] = []
    total = len(urls)
    for i, url in enumerate(urls, 1):
        logger.info(f"  [{source_label}] [{i}/{total}] {url}")
        key = make_key("scrape", url)
        text = cache_get(key)
        if text is None:
            text = _scrape_page(url)
            if text:
                cache_set(key, text, TTL_SEARCH)
            time.sleep(1.0)

        if not text:
            logger.info(f"    → empty/blocked")
            continue

        logger.info(f"    → {len(text)} chars collected")
        all_text.append(text)

    return "\n".join(all_text)


# ── LLM sweep over accumulated text ──────────────────────────────────────

def _llm_sweep(text: str, source_label: str, writer: StreamingJSONWriter) -> int:
    """Run LLM extraction on a text blob, stream new names, return count added."""
    if not text.strip():
        return 0
    # LLM context limit — send in 8000-char chunks
    chunk_size = 8000
    added = 0
    chunks = [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]
    for j, chunk in enumerate(chunks, 1):
        logger.info(f"  LLM chunk {j}/{len(chunks)} for {source_label} ({len(chunk)} chars)...")
        names = extract_company_names_llm(chunk, "Vietnam", "pharmaceutical importer distributor")
        for name in names:
            if writer.add(name, f"llm:{source_label}"):
                logger.info(f"    + {name}")
                added += 1
    return added


# ── Main entry point ──────────────────────────────────────────────────────

def discover_vietnam(on_progress: Callable[[str], None] | None = None) -> Path:
    """Full discovery pipeline for Vietnam. Streams results to JSON. Returns output path."""

    def log(msg: str) -> None:
        logger.info(msg)
        if on_progress:
            on_progress(msg)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_path = OUTPUT_DIR / f"vietnam_pharma_companies_{timestamp}.json"
    writer = StreamingJSONWriter(out_path)

    log(f"\n{'='*60}")
    log(f"Vietnam Pharma Importer/Distributor Discovery")
    log(f"Output: {out_path}")
    log(f"{'='*60}")

    # ── Phase 1: DuckDuckGo ──────────────────────────────────────────────
    log(f"\n[Phase 1/3] DuckDuckGo — LLM-generated queries...")
    ddg_text = _run_ddg_queries("Vietnam", writer)
    log(f"  DDG text collected: {len(ddg_text)} chars | companies so far: {writer.count}")

    log(f"  Running LLM sweep over DDG text...")
    added = _llm_sweep(ddg_text, "ddg", writer)
    log(f"  LLM added {added} new names | total: {writer.count}")

    # ── Phase 2: Yellow Pages Vietnam ───────────────────────────────────
    log(f"\n[Phase 2/3] Yellow Pages Vietnam — {len(YP_VIETNAM_URLS)} pages...")
    yp_text = _scrape_sources(YP_VIETNAM_URLS, "yellowpages_vn", writer)
    log(f"  YP text collected: {len(yp_text)} chars | companies so far: {writer.count}")

    log(f"  Running LLM sweep over Yellow Pages text...")
    added = _llm_sweep(yp_text, "yellowpages_vn", writer)
    log(f"  LLM added {added} new names | total: {writer.count}")

    # ── Phase 3: B2B Directories ─────────────────────────────────────────
    log(f"\n[Phase 3/3] B2B directories — {len(VIETNAM_B2B_URLS)} pages...")
    dir_text = _scrape_sources(VIETNAM_B2B_URLS, "b2b_directory", writer)
    log(f"  Directory text collected: {len(dir_text)} chars | companies so far: {writer.count}")

    log(f"  Running LLM sweep over directory text...")
    added = _llm_sweep(dir_text, "b2b_directory", writer)
    log(f"  LLM added {added} new names | total: {writer.count}")

    writer.close()
    log(f"\n{'='*60}")
    log(f"DONE — {writer.count} unique companies written to:")
    log(f"  {out_path}")
    log(f"{'='*60}")

    return out_path


# ── Backwards-compat shim so main.py still works ─────────────────────────

def discover_companies(
    country: str,
    on_progress: Callable[[str], None] | None = None,
) -> list[str]:
    if country == "Vietnam":
        out_path = discover_vietnam(on_progress=on_progress)
        data = json.loads(out_path.read_text(encoding="utf-8"))
        return [d["company_name"] for d in data]
    # Indonesia not in scope for now
    return []


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler()],
    )
    discover_vietnam()
