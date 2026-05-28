"""Configuration and API keys for the pharma-scraper."""
from __future__ import annotations

import os
from pathlib import Path

# ── API Keys (set in .env or environment) ──────────────────────────────────
OPENAI_API_KEY   = os.getenv("OPENAI_API_KEY", "")
TAVILY_API_KEY   = os.getenv("TAVILY_API_KEY", "")
HUNTER_API_KEY   = os.getenv("HUNTER_API_KEY", "")
APOLLO_API_KEY   = os.getenv("APOLLO_API_KEY", "")

# ── Output ─────────────────────────────────────────────────────────────────
OUTPUT_DIR = Path(__file__).parent / "output"
CACHE_DIR  = Path(__file__).parent / ".cache"

OUTPUT_DIR.mkdir(exist_ok=True)
CACHE_DIR.mkdir(exist_ok=True)

# ── Target markets ─────────────────────────────────────────────────────────
TARGET_COUNTRIES = ["Vietnam", "Indonesia"]

# ── Target company types ───────────────────────────────────────────────────
# These are the exact buyer segments we want for API / drug importers & distributors
TARGET_SEGMENTS = [
    "pharmaceutical importer",
    "pharmaceutical distributor",
    "drug importer",
    "API importer",                   # Active Pharmaceutical Ingredient
    "bulk drug importer",
    "medicine distributor",
    "pharma wholesale distributor",
    "drug distributor",
    "pharmaceutical wholesaler",
    "pharmaceutical trading company",
]

# ── Discovery sources (B2B directories known to list pharma importers) ─────
PHARMA_DIRECTORIES = {
    "Vietnam": [
        "https://www.tradeindia.com/search/?text=pharmaceutical+importer+vietnam",
        "https://vietnam.tradeford.com/products/Pharmaceutical-Products/",
        "https://www.importgenius.com/suppliers/vietnam-pharmaceutical",
        "https://panjiva.com/search?q=pharmaceutical&country=vn",
        "https://www.kompass.com/s/pharmaceutical/vietnam/",
        "https://www.europages.co.uk/companies/vn/pharmaceutical.html",
        "https://en.vietnamtrade.gov.vn/",
        # Vietnam pharma regulator — DAV approved importers
        "https://dav.gov.vn/",
    ],
    "Indonesia": [
        "https://www.tradeindia.com/search/?text=pharmaceutical+importer+indonesia",
        "https://indonesia.tradeford.com/products/Pharmaceutical-Products/",
        "https://www.importgenius.com/suppliers/indonesia-pharmaceutical",
        "https://panjiva.com/search?q=pharmaceutical&country=id",
        "https://www.kompass.com/s/pharmaceutical/indonesia/",
        "https://www.europages.co.uk/companies/id/pharmaceutical.html",
        # BPOM — Indonesia pharma regulator
        "https://www.bpom.go.id/",
        "https://e-registrasipangan.pom.go.id/",
    ],
}

# ── Tavily search templates ────────────────────────────────────────────────
# {country} and {segment} will be interpolated at runtime
TAVILY_QUERY_TEMPLATES = [
    "top {segment} companies in {country} list",
    "{country} {segment} company names directory",
    "{country} pharmaceutical import license companies list",
    "{country} API drug importers distributors 2024",
    "site:linkedin.com/company {segment} {country}",
    "{country} pharma wholesale distributor companies",
    "{country} medicine import export companies",
]

# ── DuckDuckGo query templates ────────────────────────────────────────────
GN_QUERY_TEMPLATES = [
    # Core segment queries
    "{country} pharmaceutical importer company list",
    "{country} pharmaceutical distributor company list",
    "{country} drug importer company",
    "{country} API importer active pharmaceutical ingredient company",
    "{country} bulk drug importer company",
    "{country} medicine distributor company",
    "{country} pharma wholesale distributor company",
    "{country} pharmaceutical wholesaler company list",
    "{country} pharmaceutical trading company",
    "{country} medicine import export company",
    # Product-specific
    "{country} generic drug importer company",
    "{country} OTC medicine distributor",
    "{country} branded pharmaceutical distributor",
    "{country} vaccine importer distributor {country}",
    "{country} medical device pharmaceutical importer",
    # Market-specific angle
    "top pharmaceutical companies {country} importers distributors",
    "leading pharma distributors {country}",
    "largest drug importers {country}",
    "pharmaceutical supply chain companies {country}",
    "pharma B2B companies {country} importer distributor",
    # Regulatory / license angle (surfaces licensed importers)
    "{country} pharmaceutical import license company",
    "{country} BPOM registered pharmaceutical importer",
    "{country} DAV approved drug importer",
    "{country} pharmaceutical import permit company",
    # LinkedIn / directory angle
    "pharmaceutical importer {country} site:linkedin.com",
    "drug distributor {country} site:linkedin.com",
    "pharma company {country} importer site:kompass.com",
    "pharmaceutical {country} site:europages.com importer",
    # Trade / news angle (often mentions company names)
    "{country} pharmaceutical import trade news company",
    "{country} pharma company news drug import 2024",
    "{country} medicine importer distributor 2023 2024",
    # Local language hints (surfaces local company names)
    "perusahaan importir farmasi {country}",          # Indonesian
    "distributor obat {country} perusahaan",           # Indonesian
    "cong ty nhap khau duoc pham {country}",           # Vietnamese
    "nha phan phoi duoc pham {country}",               # Vietnamese
]

# ── LLM model ──────────────────────────────────────────────────────────────
LLM_MODEL = "gpt-4o-mini"
LLM_TEMPERATURE = 0.0
LLM_MAX_TOKENS = 4096
