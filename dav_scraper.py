"""
Scrape all licensed pharmaceutical businesses from Vietnam DAV (Drug Administration of Vietnam)
Official source: dichvucong.dav.gov.vn

Uses Playwright to open the page in a real browser (so the ASP.NET session is valid),
intercepts the XSRF token, then pumps the API directly with requests for speed.

Usage:
    python dav_scraper.py
    python dav_scraper.py --batch-size 100 --delay 0.5
    python dav_scraper.py --headless false   # watch the browser

Output:
    output/dav_licensed_pharma_YYYYMMDD_HHMM.csv
    output/dav_licensed_pharma_YYYYMMDD_HHMM.json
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

PAGE_URL = "https://dichvucong.dav.gov.vn/DanhSachGiayChungNhanDuDieuKienKD/index"
API_URL  = "https://dichvucong.dav.gov.vn/api/services/app/danhSachDuDieuKienKD/GetAllServerPublicPaging"


def get_session_via_playwright(headless: bool = True) -> tuple[dict, dict]:
    """
    Open the DAV page in a real Chromium browser, trigger the search,
    then extract cookies + XSRF token for use with requests.
    Returns (cookies_dict, headers_dict).
    """
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        raise SystemExit("Run: pip install playwright && playwright install chromium")

    captured: dict = {"xsrf": "", "cookies": {}}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36"
        )

        # Intercept the API call to capture the live XSRF token
        def handle_request(request):
            if "GetAllServerPublicPaging" in request.url:
                xsrf = request.headers.get("x-xsrf-token", "")
                if xsrf:
                    captured["xsrf"] = xsrf
                    logger.info(f"  Captured XSRF token: {xsrf[:30]}...")

        context.on("request", handle_request)
        page = context.new_page()

        logger.info("Opening DAV page in browser...")
        page.goto(PAGE_URL, wait_until="networkidle", timeout=30_000)
        time.sleep(2)

        # Click the search button to trigger the API call
        try:
            search_btn = page.query_selector("button:has-text('TÌM KIẾM'), button.btn-primary, input[type=submit]")
            if search_btn:
                search_btn.click()
                page.wait_for_load_state("networkidle", timeout=10_000)
                logger.info("  Search triggered.")
            else:
                logger.warning("  Search button not found — trying JS click on all buttons")
                page.evaluate("document.querySelectorAll('button').forEach(b => { if(b.innerText.includes('TÌM') || b.innerText.includes('Search')) b.click(); })")
                time.sleep(3)
        except PWTimeout:
            pass

        # Extract all cookies from the browser context
        browser_cookies = context.cookies()
        captured["cookies"] = {c["name"]: c["value"] for c in browser_cookies}
        logger.info(f"  Captured {len(captured['cookies'])} cookies")

        browser.close()

    if not captured["xsrf"]:
        # Try to get XSRF from cookie directly
        captured["xsrf"] = captured["cookies"].get("XSRF-TOKEN", "")

    cookies = captured["cookies"]
    headers = {
        "Accept":           "application/json, text/javascript, */*; q=0.01",
        "Content-Type":     "application/json",
        "Origin":           "https://dichvucong.dav.gov.vn",
        "Referer":          PAGE_URL,
        "User-Agent":       "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
        "X-Requested-With": "XMLHttpRequest",
        "X-XSRF-TOKEN":     captured["xsrf"],
    }
    return cookies, headers


def fetch_page(skip: int, batch_size: int, session: requests.Session, cookies: dict, headers: dict) -> dict | None:
    payload = {
        "filter": "",
        "thongTinCoSoDatChuanGxP": {},
        "skipCount": skip,
        "maxResultCount": batch_size,
        "sorting": None,
    }
    try:
        resp = session.post(API_URL, json=payload, headers=headers, cookies=cookies, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        logger.error(f"Request failed at skip={skip}: {e}")
        return None


def scrape_all(batch_size: int = 100, delay: float = 0.8, headless: bool = True) -> list[dict]:
    logger.info("Step 1: Getting live session via Playwright...")
    cookies, headers = get_session_via_playwright(headless=headless)

    session = requests.Session()
    all_records: list[dict] = []

    logger.info("Step 2: Fetching all records via API...")
    first = fetch_page(0, batch_size, session, cookies, headers)
    if not first:
        raise SystemExit("First API call failed.")

    result = first.get("result", {})
    total  = result.get("totalCount", 0)
    items  = result.get("items", [])

    logger.info(f"Total records on server: {total}")
    all_records.extend(items)
    logger.info(f"  batch 1: +{len(items)} (total: {len(all_records)})")

    skip = batch_size
    while skip < total:
        time.sleep(delay)
        data = fetch_page(skip, batch_size, session, cookies, headers)
        if not data:
            logger.warning(f"Empty at skip={skip}, retrying...")
            time.sleep(3)
            data = fetch_page(skip, batch_size, session, cookies, headers)
        if not data:
            logger.error(f"Giving up at skip={skip}")
            skip += batch_size
            continue

        items = data.get("result", {}).get("items", [])
        all_records.extend(items)
        logger.info(f"  skip={skip}: +{len(items)} (total: {len(all_records)})")
        skip += batch_size

    logger.info(f"Done. {len(all_records)} total records.")
    return all_records


def flatten(record: dict) -> dict:
    """Flatten nested fields into a flat dict for CSV."""
    gxp = record.get("thongTinCoSoDatChuanGxP") or {}
    return {
        "certificate_number":   record.get("soGiayChungNhan", ""),
        "issue_date":           record.get("ngayCap", ""),
        "batch":                record.get("dotCap", ""),
        "issuing_authority":    record.get("coQuanCap", ""),
        "facility_name":        record.get("tenCoSo", ""),
        "address":              record.get("diaChi", ""),
        "business_type":        record.get("loaiHinh", ""),
        "status":               record.get("trangThai", ""),
        "expiry_date":          record.get("ngayHetHan", ""),
        "province":             record.get("tinh", "") or gxp.get("tinh", ""),
        "phone":                record.get("soDienThoai", "") or gxp.get("soDienThoai", ""),
        "email":                record.get("email", "") or gxp.get("email", ""),
        "representative":       record.get("nguoiDaiDien", ""),
        "notes":                record.get("ghiChu", ""),
    }


def save(records: list[dict]) -> tuple[Path, Path]:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    json_path = OUTPUT_DIR / f"dav_licensed_pharma_{timestamp}.json"
    csv_path  = OUTPUT_DIR / f"dav_licensed_pharma_{timestamp}.csv"

    json_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"JSON saved: {json_path}")

    flat = [flatten(r) for r in records]
    if flat:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(flat[0].keys()))
            writer.writeheader()
            writer.writerows(flat)
    logger.info(f"CSV  saved: {csv_path}")

    return json_path, csv_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--delay",      type=float, default=0.8)
    parser.add_argument("--headless",   type=lambda x: x.lower() != "false", default=True)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    records = scrape_all(batch_size=args.batch_size, delay=args.delay, headless=args.headless)
    if not records:
        logger.warning("No data returned.")
        return

    json_path, csv_path = save(records)
    print(f"\nScraped {len(records)} licensed pharma businesses.")
    print(f"JSON: {json_path}")
    print(f"CSV:  {csv_path}")


if __name__ == "__main__":
    main()
