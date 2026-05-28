"""
Pharma Importer & Distributor Scraper
======================================
Finds API / drug importers and distributors in Vietnam and Indonesia.

Usage:
    python main.py                          # Both countries
    python main.py --country Vietnam        # Single country
    python main.py --country Indonesia --no-contacts   # Skip contact finding
    python main.py --skip-website           # Skip website enrichment (faster)
    python main.py --limit 20              # Cap at 20 companies per country

Output:
    output/pharma_vietnam_YYYYMMDD_HHMM.csv
    output/pharma_vietnam_YYYYMMDD_HHMM.json
    output/pharma_indonesia_YYYYMMDD_HHMM.csv
    output/pharma_indonesia_YYYYMMDD_HHMM.json
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

from config import TARGET_COUNTRIES
from discovery import discover_companies
from website_scraper import find_company_website, scrape_company_website, extract_domain_from_url
from contact_finder import find_contacts
from exporter import save_csv, save_json, print_summary

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("pharma_scraper.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


def run_country(
    country: str,
    find_contacts_flag: bool = True,
    enrich_website: bool = True,
    limit: int | None = None,
) -> list[dict]:
    """Full pipeline for one country."""
    logger.info(f"\n{'#'*60}")
    logger.info(f"# Starting: {country}")
    logger.info(f"{'#'*60}")

    # ── Step 1: Discover company names ──────────────────────────────────
    company_names = discover_companies(country, on_progress=lambda m: None)

    if limit:
        company_names = company_names[:limit]
        logger.info(f"Capped at {limit} companies")

    logger.info(f"\nProcessing {len(company_names)} companies for {country}")

    results: list[dict] = []

    for idx, name in enumerate(company_names, start=1):
        logger.info(f"\n[{idx}/{len(company_names)}] {name}")

        profile: dict = {"company_name": name, "country": country, "contacts": []}

        # ── Step 2: Find company website ─────────────────────────────
        website_url: str | None = None
        if enrich_website:
            website_url = find_company_website(name, country)
            if website_url:
                logger.info(f"  Website: {website_url}")
            else:
                logger.info(f"  Website: not found")

        # ── Step 3: Enrich profile from website ──────────────────────
        if enrich_website:
            profile = scrape_company_website(name, website_url, country)
            logger.info(f"  Profile enriched: {profile.get('business_type', '?')} | {profile.get('city', '?')}")
        else:
            if website_url:
                profile["website"] = website_url
                profile["domain"] = extract_domain_from_url(website_url)

        # ── Step 4: Find decision-maker contacts ─────────────────────
        if find_contacts_flag:
            domain = profile.get("domain") or extract_domain_from_url(profile.get("website", ""))
            contacts = find_contacts(name, domain=domain, max_n=10)
            profile["contacts"] = contacts
            n_with_email = sum(1 for c in contacts if c.get("email"))
            logger.info(f"  Contacts: {len(contacts)} ({n_with_email} with email)")

        results.append(profile)
        time.sleep(0.3)  # Be polite

    # ── Step 5: Export ───────────────────────────────────────────────────
    json_path = save_json(results, country)
    csv_path  = save_csv(results, country)
    print_summary(results, country)

    logger.info(f"\nFiles saved:")
    logger.info(f"  JSON: {json_path}")
    logger.info(f"  CSV:  {csv_path}")

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Pharma importer/distributor scraper for Vietnam & Indonesia")
    parser.add_argument("--country", choices=["Vietnam", "Indonesia", "both"], default="both",
                        help="Target country (default: both)")
    parser.add_argument("--no-contacts", action="store_true",
                        help="Skip contact-finding (faster, Hunter/Apollo API credits saved)")
    parser.add_argument("--skip-website", action="store_true",
                        help="Skip website scraping (faster)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Max companies per country (default: no limit)")
    args = parser.parse_args()

    countries = (
        TARGET_COUNTRIES if args.country == "both"
        else [args.country]
    )

    for country in countries:
        run_country(
            country,
            find_contacts_flag=not args.no_contacts,
            enrich_website=not args.skip_website,
            limit=args.limit,
        )

    logger.info("\nAll done.")


if __name__ == "__main__":
    main()
