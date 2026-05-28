"""Export results to CSV and JSON."""
from __future__ import annotations

import csv
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from config import OUTPUT_DIR

logger = logging.getLogger(__name__)


def _flatten_contacts(contacts: list[dict]) -> str:
    """Flatten contacts list to a single readable string for CSV."""
    parts = []
    for c in contacts:
        name = c.get("name") or "?"
        title = c.get("title") or ""
        email = c.get("email") or ""
        parts.append(f"{name} ({title}) <{email}>".strip(" ()"))
    return " | ".join(parts)


def save_json(data: list[dict], country: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    fp = OUTPUT_DIR / f"pharma_{country.lower()}_{ts}.json"
    fp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"Saved JSON: {fp}")
    return fp


def save_csv(data: list[dict], country: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    fp = OUTPUT_DIR / f"pharma_{country.lower()}_{ts}.csv"

    fieldnames = [
        "company_name", "country", "city", "website", "domain",
        "business_type", "specialization",
        "products_imported", "key_markets",
        "founded", "employee_range", "regulatory_status",
        "contacts_summary",
        "contact_1_name", "contact_1_title", "contact_1_email",
        "contact_2_name", "contact_2_title", "contact_2_email",
        "contact_3_name", "contact_3_title", "contact_3_email",
        "linkedin_url", "source_notes",
    ]

    with open(fp, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for company in data:
            contacts = company.get("contacts") or []
            row: dict[str, Any] = {
                "company_name":     company.get("company_name") or "",
                "country":          company.get("country") or country,
                "city":             company.get("city") or "",
                "website":          company.get("website") or "",
                "domain":           company.get("domain") or "",
                "business_type":    company.get("business_type") or "",
                "specialization":   company.get("specialization") or "",
                "products_imported": ", ".join(company.get("products_imported") or []),
                "key_markets":      ", ".join(company.get("key_markets") or []),
                "founded":          company.get("founded") or "",
                "employee_range":   company.get("employee_range") or "",
                "regulatory_status": company.get("regulatory_status") or "",
                "contacts_summary": _flatten_contacts(contacts),
                "linkedin_url":     company.get("linkedin_url") or "",
                "source_notes":     company.get("source_notes") or "",
            }
            # Expand first 3 contacts into dedicated columns
            for i, c in enumerate(contacts[:3], start=1):
                row[f"contact_{i}_name"]  = c.get("name") or ""
                row[f"contact_{i}_title"] = c.get("title") or ""
                row[f"contact_{i}_email"] = c.get("email") or ""
            writer.writerow(row)

    logger.info(f"Saved CSV: {fp}")
    return fp


def print_summary(data: list[dict], country: str) -> None:
    print(f"\n{'='*60}")
    print(f"RESULTS — {country} Pharma Importers & Distributors")
    print(f"{'='*60}")
    print(f"Total companies: {len(data)}")

    with_website  = sum(1 for c in data if c.get("website"))
    with_contacts = sum(1 for c in data if c.get("contacts"))
    with_emails   = sum(1 for c in data if any(ct.get("email") for ct in (c.get("contacts") or [])))

    print(f"  With website:   {with_website}")
    print(f"  With contacts:  {with_contacts}")
    print(f"  With emails:    {with_emails}")
    print()

    for i, c in enumerate(data[:10], start=1):
        name = c.get("company_name") or "?"
        btype = c.get("business_type") or ""
        city = c.get("city") or ""
        n_contacts = len(c.get("contacts") or [])
        print(f"  {i:2}. {name} [{btype}] {city} — {n_contacts} contacts")

    if len(data) > 10:
        print(f"  ... and {len(data)-10} more")
    print()
