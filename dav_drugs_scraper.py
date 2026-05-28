"""
Scrape all 53,814 registered drugs from Vietnam DAV drug registry.
Extracts unique importer/registering companies with their drug portfolios.

API: POST /api/services/app/soDangKy/GetAllPublicServerPaging

NOTE: If you get 0 results, session expired — get a fresh cURL from DevTools
      and update COOKIES + XSRF_TOKEN below.

Usage:
    python dav_drugs_scraper.py                  # scrape all, extract importers
    python dav_drugs_scraper.py --batch-size 100
    python dav_drugs_scraper.py --delay 0.5

Output:
    output/dav_importers_YYYYMMDD_HHMM.csv       <- unique importer companies
    output/dav_drugs_raw_YYYYMMDD_HHMM.json      <- all raw drug records
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

API_URL  = "https://dichvucong.dav.gov.vn/api/services/app/soDangKy/GetAllPublicServerPaging"
PAGE_URL = "https://dichvucong.dav.gov.vn/congbothuoc/index"

# ── Update these if session expires (copy fresh cURL from DevTools) ────────
COOKIES = {
    "Abp.Localization.CultureName":  "vi",
    "ASP.NET_SessionId":             "aejreb2jb1k254yuh1lvsdo5",
    "__RequestVerificationToken":    "DGvAgA3-yXU9LCDvKFTKMN_IUL-SX05XODQA28NvZGzM7C6AZ8U10QW5HOQCWYS8c6WWLyebRIkCnzsHg9ck5jRZwF41",
    "SRV":                           "2ddae073-c2f3-4e19-9e59-6156b85527d9",
    "XSRF-TOKEN":                    "KTB41D-i6z7_A3yGPPKHYDs8sadyXlQnpi8_uD4RW9P9JYXuWjJPFXr_GdKGm2sICW6IJic8vrPiTH8AP869pt8vxlg1",
}
XSRF_TOKEN = "KTB41D-i6z7_A3yGPPKHYDs8sadyXlQnpi8_uD4RW9P9JYXuWjJPFXr_GdKGm2sICW6IJic8vrPiTH8AP869pt8vxlg1"

HEADERS = {
    "Accept":           "application/json, text/javascript, */*; q=0.01",
    "Content-Type":     "application/json",
    "Origin":           "https://dichvucong.dav.gov.vn",
    "Referer":          PAGE_URL,
    "User-Agent":       "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "X-Requested-With": "XMLHttpRequest",
    "X-XSRF-TOKEN":     XSRF_TOKEN,
}


def fetch_page(skip: int, batch_size: int, session: requests.Session) -> dict | None:
    payload = {
        "SoDangKyThuoc": {},
        "KichHoat": True,
        "skipCount": skip,
        "maxResultCount": batch_size,
        "sorting": None,
    }
    for attempt in range(3):
        try:
            resp = session.post(API_URL, json=payload, headers=HEADERS, cookies=COOKIES, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            logger.warning(f"Attempt {attempt+1} failed at skip={skip}: {e}")
            time.sleep(2 * (attempt + 1))
    return None


def scrape_all(batch_size: int = 100, delay: float = 0.5) -> list[dict]:
    session = requests.Session()
    all_items: list[dict] = []

    logger.info("Fetching first batch...")
    first = fetch_page(0, batch_size, session)
    if not first:
        raise SystemExit("First request failed — session may have expired.")

    total = first.get("result", {}).get("totalCount", 0)
    items = first.get("result", {}).get("items", [])
    all_items.extend(items)
    logger.info(f"Total drugs in registry: {total}")
    logger.info(f"  skip=0: +{len(items)} (total: {len(all_items)})")

    skip = batch_size
    while skip < total:
        time.sleep(delay)
        data = fetch_page(skip, batch_size, session)
        if not data:
            logger.error(f"Failed at skip={skip}, skipping batch.")
            skip += batch_size
            continue
        items = data.get("result", {}).get("items", [])
        all_items.extend(items)
        if skip % 1000 == 0 or skip + batch_size >= total:
            logger.info(f"  skip={skip}: +{len(items)} (total: {len(all_items)})")
        skip += batch_size

    logger.info(f"Done. {len(all_items)} drug records fetched.")
    return all_items


def extract_importers(drugs: list[dict]) -> list[dict]:
    """
    Group drugs by registering company (importer).
    Returns one row per unique importer with their drug count and sample products.
    """
    importers: dict[str, dict] = {}

    for drug in drugs:
        company_info = drug.get("congTyDangKy") or {}
        name = (company_info.get("tenCongTyDangKy") or "").strip()
        if not name:
            continue

        key = name.lower()
        if key not in importers:
            importers[key] = {
                "company_name":         name,
                "address":              (company_info.get("diaChiDangKy") or "").strip(),
                "country":              (company_info.get("nuocDangKy") or "").strip(),
                "drug_count":           0,
                "sample_drugs":         [],
                "manufacturers":        set(),
                "registration_numbers": [],
            }

        entry = importers[key]
        entry["drug_count"] += 1

        drug_name = (drug.get("tenThuoc") or "").strip()
        if drug_name and len(entry["sample_drugs"]) < 5:
            entry["sample_drugs"].append(drug_name)

        mfr_info = drug.get("congTySanXuat") or {}
        mfr = (mfr_info.get("tenCongTySanXuat") or "").strip()
        if mfr:
            entry["manufacturers"].add(mfr)

        reg_no = (drug.get("soDangKy") or "").strip()
        if reg_no and len(entry["registration_numbers"]) < 3:
            entry["registration_numbers"].append(reg_no)

    # Flatten sets/lists to strings
    rows = []
    for entry in sorted(importers.values(), key=lambda x: -x["drug_count"]):
        rows.append({
            "company_name":         entry["company_name"],
            "address":              entry["address"],
            "country":              entry["country"],
            "drug_count":           entry["drug_count"],
            "sample_drugs":         " | ".join(entry["sample_drugs"]),
            "sample_manufacturers": " | ".join(list(entry["manufacturers"])[:3]),
            "sample_reg_numbers":   " | ".join(entry["registration_numbers"]),
            "source":               "DAV Vietnam Drug Registry",
        })

    return rows


def save(drugs: list[dict], importers: list[dict]) -> tuple[Path, Path, Path]:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")

    # Save raw drugs JSON
    raw_path = OUTPUT_DIR / f"dav_drugs_raw_{timestamp}.json"
    raw_path.write_text(json.dumps(drugs, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Raw JSON: {raw_path}")

    # Save importers CSV
    csv_path = OUTPUT_DIR / f"dav_importers_{timestamp}.csv"
    if importers:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(importers[0].keys()))
            writer.writeheader()
            writer.writerows(importers)
    logger.info(f"Importers CSV: {csv_path}")

    # Save importers JSON
    imp_json_path = OUTPUT_DIR / f"dav_importers_{timestamp}.json"
    imp_json_path.write_text(json.dumps(importers, ensure_ascii=False, indent=2), encoding="utf-8")

    return raw_path, csv_path, imp_json_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size",   type=int,   default=100)
    parser.add_argument("--delay",        type=float, default=0.5)
    parser.add_argument("--skip-raw",     action="store_true",
                        help="Don't save the raw drugs JSON (saves disk space)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    drugs = scrape_all(batch_size=args.batch_size, delay=args.delay)
    if not drugs:
        logger.warning("No data — session may have expired.")
        return

    logger.info("Extracting unique importer companies...")
    importers = extract_importers(drugs)
    logger.info(f"Unique importers found: {len(importers)}")

    if args.skip_raw:
        drugs = []  # don't save raw

    raw_path, csv_path, imp_json = save(drugs, importers)

    print(f"\n{'='*50}")
    print(f"Total drugs scraped:      {len(drugs) if drugs else 'skipped'}")
    print(f"Unique importer companies: {len(importers)}")
    print(f"Importers CSV:  {csv_path}")
    print(f"Importers JSON: {imp_json}")
    if drugs:
        print(f"Raw drugs JSON: {raw_path}")
    print(f"{'='*50}")
    print("\nTop 10 importers by drug count:")
    for r in importers[:10]:
        print(f"  {r['drug_count']:4d} drugs — {r['company_name'][:60]}")


if __name__ == "__main__":
    main()
