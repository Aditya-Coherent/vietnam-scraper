"""
Scrape all GxP-certified pharmaceutical facilities from Vietnam DAV.
GDP/GSP certified = licensed importers and distributors.

API: POST /api/services/app/danhMucCoSoDatChuanGxP/GetAllPublicServerPaging

NOTE: Session cookies expire. If you get 0 results, re-run the DevTools
      cURL capture and update COOKIES / XSRF_TOKEN below.

Usage:
    python dav_gxp_scraper.py
    python dav_gxp_scraper.py --filter GDP   # only distributors/importers
    python dav_gxp_scraper.py --filter GSP   # only storage/warehousing

Output:
    output/dav_gxp_pharma_YYYYMMDD_HHMM.csv
    output/dav_gxp_pharma_YYYYMMDD_HHMM.json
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

API_URL  = "https://dichvucong.dav.gov.vn/api/services/app/danhMucCoSoDatChuanGxP/GetAllPublicServerPaging"
PAGE_URL = "https://dichvucong.dav.gov.vn/danhsachcosochuangxp/index"

# ── Paste fresh values from DevTools cURL if session expires ──────────────
COOKIES = {
    "Abp.Localization.CultureName":  "vi",
    "ASP.NET_SessionId":             "aejreb2jb1k254yuh1lvsdo5",
    "__RequestVerificationToken":    "DGvAgA3-yXU9LCDvKFTKMN_IUL-SX05XODQA28NvZGzM7C6AZ8U10QW5HOQCWYS8c6WWLyebRIkCnzsHg9ck5jRZwF41",
    "SRV":                           "2ddae073-c2f3-4e19-9e59-6156b85527d9",
    "XSRF-TOKEN":                    "4zsZ2mntQEeFjGuci0CQPDDSRlAj2acEQwAj2ExCQQ4CBOxIImfumFLyTblMzSUk6J3mxnSiXvt-Olx9adshE6-l-2w1",
}
XSRF_TOKEN = "4zsZ2mntQEeFjGuci0CQPDDSRlAj2acEQwAj2ExCQQ4CBOxIImfumFLyTblMzSUk6J3mxnSiXvt-Olx9adshE6-l-2w1"

HEADERS = {
    "Accept":           "application/json, text/javascript, */*; q=0.01",
    "Content-Type":     "application/json",
    "Origin":           "https://dichvucong.dav.gov.vn",
    "Referer":          PAGE_URL,
    "User-Agent":       "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "X-Requested-With": "XMLHttpRequest",
    "X-XSRF-TOKEN":     XSRF_TOKEN,
}

# GxP type keywords that indicate importer/distributor (not just manufacturer)
IMPORT_DIST_TYPES = ["GDP", "GSP", "GDP/GSP", "GSP/GDP"]


def fetch_page(skip: int, batch_size: int, session: requests.Session) -> dict | None:
    payload = {
        "thongTinCoSoDatChuanGxP": {},
        "skipCount": skip,
        "maxResultCount": batch_size,
        "sorting": None,
    }
    try:
        resp = session.post(API_URL, json=payload, headers=HEADERS, cookies=COOKIES, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        logger.error(f"Request failed at skip={skip}: {e}")
        return None


def scrape_all(batch_size: int = 100, delay: float = 0.8) -> list[dict]:
    session = requests.Session()
    all_records: list[dict] = []

    logger.info("Fetching first batch to get total count...")
    first = fetch_page(0, batch_size, session)
    if not first:
        raise SystemExit("First request failed — session may have expired, get a fresh cURL.")

    result = first.get("result", {})
    total  = result.get("totalCount", 0)
    items  = result.get("items", [])

    logger.info(f"Total records: {total}")
    all_records.extend(items)
    logger.info(f"  batch 1: +{len(items)} (total: {len(all_records)})")

    skip = batch_size
    while skip < total:
        time.sleep(delay)
        data = fetch_page(skip, batch_size, session)
        if not data:
            logger.warning(f"Empty at skip={skip}, retrying...")
            time.sleep(3)
            data = fetch_page(skip, batch_size, session)
        if not data:
            logger.error(f"Giving up at skip={skip}")
            skip += batch_size
            continue

        items = data.get("result", {}).get("items", [])
        all_records.extend(items)
        logger.info(f"  skip={skip}: +{len(items)} (total: {len(all_records)})")
        skip += batch_size

    logger.info(f"Scraping complete. {len(all_records)} records.")
    return all_records


def gxp_type_label(r: dict) -> str:
    types = []
    if r.get("isGSP"): types.append("GSP")
    if r.get("isGMP"): types.append("GMP")
    if r.get("isGLP"): types.append("GLP")
    if r.get("isGMPNuocNgoai"): types.append("GMP-Foreign")
    return "/".join(types) if types else (r.get("nguyenTacGxP") or r.get("tieuChuan") or "GxP")


def flatten(r: dict) -> dict:
    return {
        "facility_name":      r.get("tenCoSo", "").strip(),
        "gxp_type":           gxp_type_label(r),
        "is_gsp":             "Yes" if r.get("isGSP") else "",
        "is_gmp":             "Yes" if r.get("isGMP") else "",
        "is_glp":             "Yes" if r.get("isGLP") else "",
        "certificate_scope":  r.get("phamViChungNhan", "").strip(),
        "standard":           r.get("tieuChuan", "").strip(),
        "certificate_id":     str(r.get("maSo", "")),
        "issue_date":         r.get("ngayCap", ""),
        "expiry_date":        r.get("ngayHetHan", ""),
        "address":            r.get("diaChiCoSo", "").strip(),
        "notes":              (r.get("ghiChu") or "").strip(),
        "notes_en":           (r.get("ghiChu_TiengAnh") or "").strip(),
    }


def save(records: list[dict], suffix: str = "") -> tuple[Path, Path]:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    name = f"dav_gxp_pharma{suffix}_{timestamp}"
    json_path = OUTPUT_DIR / f"{name}.json"
    csv_path  = OUTPUT_DIR / f"{name}.csv"

    json_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    flat = [flatten(r) for r in records]
    if flat:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(flat[0].keys()))
            writer.writeheader()
            writer.writerows(flat)

    logger.info(f"JSON: {json_path}")
    logger.info(f"CSV:  {csv_path}")
    return json_path, csv_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--delay",      type=float, default=0.8)
    parser.add_argument("--filter",     type=str, default=None,
                        help="Filter by GxP type e.g. GDP, GSP, GMP (case-insensitive)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    records = scrape_all(batch_size=args.batch_size, delay=args.delay)

    if not records:
        logger.warning("No data returned — session may have expired.")
        return

    # Show breakdown by GxP type
    from collections import Counter
    types = Counter(gxp_type_label(r) for r in records)
    logger.info("Breakdown by GxP type:")
    for t, n in types.most_common():
        logger.info(f"  {t}: {n}")

    # Optionally filter to GSP only (distributors/importers)
    if args.filter:
        f = args.filter.upper()
        records = [r for r in records if f in gxp_type_label(r).upper()]
        logger.info(f"After filter '{args.filter}': {len(records)} records")
        suffix = f"_{args.filter.upper()}"
    else:
        suffix = "_all"

    json_path, csv_path = save(records, suffix)
    print(f"\nScraped {len(records)} GxP-certified facilities.")
    print(f"JSON: {json_path}")
    print(f"CSV:  {csv_path}")


if __name__ == "__main__":
    main()
