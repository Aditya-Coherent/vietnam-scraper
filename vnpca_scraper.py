"""
Scrape all member companies from the Vietnam Pharmaceutical Companies Association (VNPCA).

API endpoint: https://vnpca.org.vn/wp-content/plugins/fvn-account/ajax.php
  task=account.account.clientItems
  Paginated, 20 per page, total ~203 companies.

Usage:
    python vnpca_scraper.py
    python vnpca_scraper.py --per-page 20 --output output/vnpca_companies.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import time
from datetime import datetime
from pathlib import Path

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

API_URL = "https://vnpca.org.vn/wp-content/plugins/fvn-account/ajax.php"

BASE_PARAMS = {
    "task": "account.account.clientItems",
    "area": "",
    "keyword": "",
    "partner_type": "",
    "company_type": "",
    "business_type": "",
    "work_category": "",
    "order_by": "meta.order_no",
    "order_type": "DESC",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/148.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "content-type": "application/json",
    "cookie": "pll_language=en",
    "Referer": "https://vnpca.org.vn/en/archive-profile/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}


def fetch_page(page: int, per_page: int, total: int) -> list[dict]:
    """Fetch one page from the VNPCA API. Returns list of raw company dicts."""
    params = {
        **BASE_PARAMS,
        "total": total,
        "page": page,
        "per_page": per_page,
    }
    try:
        resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        # The API wraps results; handle both list and dict-with-items responses
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            # Common patterns: data["data"], data["items"], data["results"]
            for key in ("data", "items", "results", "list", "records"):
                if isinstance(data.get(key), list):
                    return data[key]
            # Fallback: look for any list value
            for val in data.values():
                if isinstance(val, list) and val:
                    return val
        logger.warning(f"Unexpected response shape on page {page}: {str(data)[:200]}")
        return []
    except Exception as e:
        logger.error(f"Failed to fetch page {page}: {e}")
        return []


def probe_total(per_page: int = 20) -> int:
    """Fetch page 1 to discover the real total from the API response."""
    try:
        params = {**BASE_PARAMS, "total": 1, "page": 1, "per_page": per_page}
        resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):
            for key in ("total", "total_count", "count", "totalCount"):
                if isinstance(data.get(key), int):
                    return data[key]
    except Exception as e:
        logger.warning(f"Could not probe total: {e}")
    return 203  # known value from browser observation


def _flatten(record: dict, prefix: str = "", result: dict | None = None) -> dict:
    """Recursively flatten a nested dict into dot-notation keys."""
    if result is None:
        result = {}
    for k, v in record.items():
        full_key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            _flatten(v, full_key, result)
        elif isinstance(v, list):
            result[full_key] = json.dumps(v, ensure_ascii=False)
        else:
            result[full_key] = v
    return result


def scrape_all(per_page: int = 20, delay: float = 0.5) -> list[dict]:
    """Fetch every page and return all company records."""
    total = probe_total(per_page)
    n_pages = math.ceil(total / per_page)
    logger.info(f"VNPCA: {total} companies across {n_pages} pages (per_page={per_page})")

    all_records: list[dict] = []
    seen_ids: set = set()

    for page in range(1, n_pages + 1):
        logger.info(f"  Fetching page {page}/{n_pages}...")
        items = fetch_page(page, per_page, total)
        if not items:
            logger.warning(f"  Page {page} returned no items — stopping early")
            break

        new = 0
        for item in items:
            uid = item.get("id") or item.get("ID") or item.get("user_id") or id(item)
            if uid in seen_ids:
                continue
            seen_ids.add(uid)
            all_records.append(item)
            new += 1

        logger.info(f"  Page {page}: {new} new records | total so far: {len(all_records)}")
        time.sleep(delay)

    logger.info(f"Done. {len(all_records)} unique companies fetched.")
    return all_records


def save_csv(records: list[dict], path: Path) -> Path:
    if not records:
        logger.warning("No records to save.")
        return path

    # Flatten all records to find union of all keys
    flat_records = [_flatten(r) for r in records]
    all_keys: list[str] = []
    seen_keys: set[str] = set()
    for r in flat_records:
        for k in r:
            if k not in seen_keys:
                all_keys.append(k)
                seen_keys.add(k)

    # Put common/readable fields first
    priority = ["id", "title", "name", "company_name", "meta.company_name",
                "meta.name", "meta.address", "meta.phone", "meta.email",
                "meta.website", "meta.description", "meta.order_no"]
    ordered = [k for k in priority if k in seen_keys]
    ordered += [k for k in all_keys if k not in set(ordered)]

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=ordered, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(flat_records)

    logger.info(f"CSV saved: {path} ({len(records)} rows)")
    return path


def save_json(records: list[dict], path: Path) -> Path:
    path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"JSON saved: {path} ({len(records)} records)")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape VNPCA member companies")
    parser.add_argument("--per-page", type=int, default=20, help="Items per page (default 20)")
    parser.add_argument("--delay", type=float, default=0.5, help="Delay between pages in seconds")
    parser.add_argument("--output", type=str, default=None, help="Output CSV path (auto-named if omitted)")
    args = parser.parse_args()

    records = scrape_all(per_page=args.per_page, delay=args.delay)

    ts = datetime.now().strftime("%Y%m%d_%H%M")
    base = args.output or str(OUTPUT_DIR / f"vnpca_companies_{ts}")
    base_path = Path(base)

    save_json(records, base_path.with_suffix(".json"))
    save_csv(records, base_path.with_suffix(".csv"))


if __name__ == "__main__":
    main()
