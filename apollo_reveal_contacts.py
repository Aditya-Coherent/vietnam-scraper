"""
Find and reveal 1-2 decision-maker contacts per VNPCA company using Apollo.
Stops automatically before 300 credits are used.

Strategy:
  1. Search people at company (free — no credits)
  2. Score by title relevance — pick best 1-2 with has_email=True
  3. Reveal only those (costs 1 credit each)
  4. Hard stop at MAX_CREDITS reveals

Usage:
    python apollo_reveal_contacts.py
    python apollo_reveal_contacts.py --max-credits 100   # test with fewer credits
    python apollo_reveal_contacts.py --per-company 1     # only 1 contact per company

Output:
    output/vnpca_revealed_contacts_YYYYMMDD_HHMM.csv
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

OUTPUT_DIR    = Path(__file__).parent / "output"
APOLLO_KEY    = "VpOxG_9shXsCPdasUXvY5Q"
SEARCH_URL    = "https://api.apollo.io/api/v1/mixed_people/api_search"
REVEAL_URL    = "https://api.apollo.io/api/v1/people/match"

# Title priority score — higher = more relevant for pharma import outreach
TITLE_SCORES = {
    "import":           10,
    "procurement":      10,
    "purchasing":       10,
    "sourcing":          9,
    "regulatory":        9,
    "general director":  8,
    "managing director": 8,
    "general manager":   8,
    "ceo":               8,
    "chief executive":   8,
    "country manager":   7,
    "business development": 7,
    "commercial":        7,
    "supply chain":      6,
    "logistics":         6,
    "trade":             6,
    "medical":           5,
    "director":          4,
    "manager":           3,
    "head":              3,
    "vice":              2,
    "deputy":            2,
}


def title_score(title: str) -> int:
    t = title.lower()
    return max((v for k, v in TITLE_SCORES.items() if k in t), default=0)


def search_people(company_name: str, page: int = 1) -> list[dict]:
    try:
        resp = requests.post(
            SEARCH_URL,
            headers={"Content-Type": "application/json", "Cache-Control": "no-cache", "X-Api-Key": APOLLO_KEY},
            json={"q_organization_name": company_name, "per_page": 25, "page": page},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json().get("people", [])
    except Exception as e:
        logger.warning(f"Search failed for '{company_name}': {e}")
        return []


def reveal_person(person_id: str) -> dict | None:
    """Reveal full contact details for one person. Costs 1 credit."""
    try:
        resp = requests.post(
            REVEAL_URL,
            headers={"Content-Type": "application/json", "Cache-Control": "no-cache", "X-Api-Key": APOLLO_KEY},
            json={"id": person_id, "reveal_personal_emails": False},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("person") or data.get("match")
    except Exception as e:
        logger.warning(f"Reveal failed for id={person_id}: {e}")
        return None


def pick_best_candidates(people: list[dict], per_company: int) -> list[dict]:
    """Score and pick the best N candidates with has_email=True."""
    scored = []
    for p in people:
        if not p.get("has_email"):
            continue
        score = title_score(p.get("title") or "")
        scored.append((score, p))

    # Sort by score descending
    scored.sort(key=lambda x: -x[0])

    # Return top N, but if no titled ones found, fall back to any with email
    top = [p for _, p in scored[:per_company]]

    if not top:
        # Fallback: anyone with has_email regardless of title
        with_email = [p for p in people if p.get("has_email")][:per_company]
        top = with_email

    return top


def flatten_revealed(p: dict, company_name: str, company_row: dict) -> dict:
    phones = p.get("phone_numbers") or []
    phone  = phones[0].get("sanitized_number", "") if phones else ""
    return {
        "company_name":          company_name,
        "company_address":       company_row.get("address", ""),
        "company_phone":         company_row.get("phone", ""),
        "company_email":         company_row.get("email", ""),
        "company_website":       company_row.get("website", ""),
        "contact_name":          p.get("name", ""),
        "contact_first_name":    p.get("first_name", ""),
        "contact_last_name":     p.get("last_name", ""),
        "contact_title":         p.get("title", ""),
        "contact_email":         p.get("email", ""),
        "contact_phone":         phone,
        "contact_linkedin":      p.get("linkedin_url", ""),
        "contact_seniority":     p.get("seniority", ""),
        "contact_city":          p.get("city", ""),
        "source":                "Apollo (revealed)",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-credits",  type=int,   default=280,
                        help="Hard stop after this many reveals (default 280, safe under 300)")
    parser.add_argument("--per-company",  type=int,   default=2,
                        help="Max contacts to reveal per company (default 2)")
    parser.add_argument("--delay",        type=float, default=1.0)
    parser.add_argument("--limit",        type=int,   default=None,
                        help="Cap number of companies (for testing)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    # Load companies — skip VNPCA (already processed) unless --all flag set
    parser2 = argparse.ArgumentParser(add_help=False)
    parser2.add_argument("--all", action="store_true")
    extra, _ = parser2.parse_known_args()

    master_path = sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1]
    logger.info(f"Loading: {master_path}")

    # Load already-revealed company names to skip
    already_done: set[str] = set()
    for p in OUTPUT_DIR.glob("vnpca_revealed_contacts_*.csv"):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                already_done.add(r.get("company_name", "").strip().lower())

    companies = []
    with open(master_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            src = r.get("source", "")
            name_lower = r.get("company_name", "").strip().lower()
            if not extra.all and "VNPCA" in src:
                continue  # already processed VNPCA
            if name_lower in already_done:
                continue  # skip already revealed
            companies.append(r)

    if args.limit:
        companies = companies[:args.limit]

    logger.info(f"Companies to process: {len(companies)}")
    logger.info(f"Max reveals (credits): {args.max_credits}")
    logger.info(f"Per company: {args.per_company}")

    credits_used  = 0
    all_contacts: list[dict] = []
    skipped       = 0

    for idx, company in enumerate(companies, 1):
        if credits_used >= args.max_credits:
            logger.info(f"Credit limit reached ({credits_used}). Stopping.")
            break

        name = company.get("company_name", "").strip()
        logger.info(f"[{idx}/{len(companies)}] {name[:50]} | credits used: {credits_used}/{args.max_credits}")

        # Search (free)
        people = search_people(name)
        if not people:
            short = name.split("(")[0].strip()
            if short != name:
                people = search_people(short)
                time.sleep(args.delay)

        if not people:
            vn_name = company.get("company_name_vn", "").strip()
            if vn_name:
                people = search_people(vn_name)
                time.sleep(args.delay)

        if not people:
            logger.info(f"  No people found — skipping")
            skipped += 1
            time.sleep(args.delay)
            continue

        # Pick best candidates (free scoring)
        candidates = pick_best_candidates(people, args.per_company)

        if not candidates:
            logger.info(f"  {len(people)} people found but none have email — skipping")
            skipped += 1
            time.sleep(args.delay)
            continue

        logger.info(f"  {len(people)} people found, revealing {len(candidates)} best")

        for candidate in candidates:
            if credits_used >= args.max_credits:
                logger.warning(f"Credit limit hit mid-company. Stopping reveals.")
                break

            cid   = candidate.get("id", "")
            title = candidate.get("title") or ""
            fname = candidate.get("first_name") or ""
            logger.info(f"  Revealing: {fname}*** | {title[:40]} (score={title_score(title)})")

            revealed = reveal_person(cid)
            credits_used += 1

            if not revealed:
                logger.warning(f"  Reveal returned nothing for id={cid}")
                continue

            contact = flatten_revealed(revealed, name, company)
            all_contacts.append(contact)
            logger.info(f"  Got: {contact['contact_name']} | {contact['contact_email'] or '[no email]'}")
            time.sleep(args.delay)

    logger.info(f"\nDone. Credits used: {credits_used} | Contacts revealed: {len(all_contacts)} | Skipped: {skipped}")

    if not all_contacts:
        logger.warning("No contacts found.")
        return

    # Save
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    csv_path  = OUTPUT_DIR / f"all_revealed_contacts_{timestamp}.csv"
    json_path = OUTPUT_DIR / f"all_revealed_contacts_{timestamp}.json"

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_contacts[0].keys()))
        writer.writeheader()
        writer.writerows(all_contacts)

    json_path.write_text(json.dumps(all_contacts, ensure_ascii=False, indent=2), encoding="utf-8")

    has_email = sum(1 for c in all_contacts if c.get("contact_email"))
    has_phone = sum(1 for c in all_contacts if c.get("contact_phone"))

    print(f"\n{'='*50}")
    print(f"Credits used:       {credits_used}")
    print(f"Contacts revealed:  {len(all_contacts)}")
    print(f"With email:         {has_email}")
    print(f"With phone:         {has_phone}")
    print(f"CSV:  {csv_path}")
    print(f"JSON: {json_path}")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
