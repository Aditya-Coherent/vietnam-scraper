"""
Find decision-maker contacts for VNPCA pharma companies using Apollo free people search.

Free tier returns: name, title, LinkedIn URL (no email — needs export credits).
We use this to build a people list per company.

Usage:
    python apollo_people_scraper.py
    python apollo_people_scraper.py --limit 20   # test on first 20 companies

Output:
    output/vnpca_contacts_YYYYMMDD_HHMM.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import time
from datetime import datetime
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

APOLLO_KEY = "VpOxG_9shXsCPdasUXvY5Q"
API_URL    = "https://api.apollo.io/api/v1/mixed_people/api_search"

PHARMA_TITLES = [
    "import manager", "import director", "general director", "managing director",
    "general manager", "country manager", "ceo", "chief executive",
    "procurement manager", "purchasing manager", "sourcing manager",
    "regulatory affairs", "regulatory manager", "regulatory director",
    "business development", "commercial director", "commercial manager",
    "supply chain", "logistics manager", "trade manager",
    "sales director", "sales manager", "marketing director",
    "medical director", "medical manager",
]


def search_people(company_name: str, page: int = 1) -> list[dict]:
    try:
        resp = requests.post(
            API_URL,
            headers={
                "Content-Type":  "application/json",
                "Cache-Control": "no-cache",
                "X-Api-Key":     APOLLO_KEY,
            },
            json={
                "q_organization_name": company_name,
                "per_page":            25,
                "page":                page,
            },
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json().get("people", [])
    except Exception as e:
        logger.warning(f"Apollo failed for '{company_name}': {e}")
        return []


def extract_person(p: dict, company_name: str) -> dict:
    return {
        "company_name":  company_name,
        "name":          (p.get("name") or "").strip(),
        "title":         (p.get("title") or "").strip(),
        "email":         (p.get("email") or "").strip(),
        "linkedin_url":  (p.get("linkedin_url") or "").strip(),
        "city":          (p.get("city") or "").strip(),
        "country":       (p.get("country") or "").strip(),
        "seniority":     (p.get("seniority") or "").strip(),
        "departments":   ", ".join(p.get("departments") or []),
        "apollo_id":     p.get("id", ""),
    }


def is_relevant(person: dict) -> bool:
    title = person.get("title", "").lower()
    return any(t in title for t in PHARMA_TITLES)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="Cap number of companies")
    parser.add_argument("--delay", type=float, default=1.2, help="Seconds between API calls")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    # Load VNPCA companies from master CSV
    master_path = sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1]
    logger.info(f"Loading from: {master_path}")

    companies = []
    with open(master_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if "VNPCA" in r.get("source", ""):
                companies.append(r)

    if args.limit:
        companies = companies[:args.limit]

    logger.info(f"Processing {len(companies)} VNPCA companies...")

    all_contacts: list[dict] = []
    found_count = 0

    for idx, company in enumerate(companies, 1):
        name = company.get("company_name", "").strip()
        existing_email = company.get("email", "").strip()

        logger.info(f"[{idx}/{len(companies)}] {name}")

        # Search page 1 and page 2 to get more people
        people = []
        for page in [1, 2]:
            batch = search_people(name, page=page)
            if not batch:
                break
            people.extend(batch)
            if len(batch) < 25:
                break
            time.sleep(args.delay)

        if not people:
            # Try shorter name (remove legal suffixes)
            short = name.split("(")[0].strip()
            if short != name:
                people = search_people(short)
                time.sleep(args.delay)

        if not people:
            # Try Vietnamese name from master CSV
            vn_name = company.get("company_name_vn", "").strip()
            if vn_name and vn_name != name:
                people = search_people(vn_name)
                time.sleep(args.delay)

        relevant = [p for p in people if is_relevant(extract_person(p, name))]
        # If no relevant titles found, take top 5 by seniority
        if not relevant:
            relevant = people[:5]

        for p in relevant:
            contact = extract_person(p, name)
            # Add existing info from master CSV
            contact["company_phone"]   = company.get("phone", "")
            contact["company_email"]   = existing_email
            contact["company_website"] = company.get("website", "")
            contact["company_address"] = company.get("address", "")
            all_contacts.append(contact)

        logger.info(f"  Found {len(people)} people, {len(relevant)} relevant")
        if relevant:
            found_count += 1

        time.sleep(args.delay)

    logger.info(f"\nDone. {len(all_contacts)} contacts across {found_count}/{len(companies)} companies.")

    # Save
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    csv_path  = OUTPUT_DIR / f"vnpca_contacts_{timestamp}.csv"
    json_path = OUTPUT_DIR / f"vnpca_contacts_{timestamp}.json"

    if all_contacts:
        fields = list(all_contacts[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(all_contacts)

        json_path.write_text(json.dumps(all_contacts, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\nTotal contacts found: {len(all_contacts)}")
    print(f"Companies with contacts: {found_count}/{len(companies)}")
    print(f"CSV:  {csv_path}")
    print(f"JSON: {json_path}")
    print(f"\nNote: Emails shown where Apollo free tier reveals them.")
    print(f"      Use export credits to unlock remaining emails.")


if __name__ == "__main__":
    main()
