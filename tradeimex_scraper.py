"""
Scrape all paginated company data from tradeimex.in using Playwright.

Extracts table data directly via JS DOM queries so overlays/popups
cannot block access to the underlying data.

Usage:
    python tradeimex_scraper.py
    python tradeimex_scraper.py --max-pages 5    # test run
    python tradeimex_scraper.py --headless false  # watch the browser

Output:
    output/vietnam-drugs-importer_YYYYMMDD_HHMM.json
    output/vietnam-drugs-importer_YYYYMMDD_HHMM.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

# JS that nukes every modal/overlay/backdrop and returns table rows
# Runs inside the browser — not affected by visual overlays
EXTRACT_AND_CLEAN_JS = """
() => {
    // ── 1. Nuke all overlays ──────────────────────────────────────────
    const overlaySelectors = [
        '.modal-backdrop', '.modal', '.popup', '.overlay',
        '[class*="modal"]', '[class*="popup"]', '[class*="overlay"]',
        '[id*="modal"]', '[id*="popup"]', '[id*="login"]', '[id*="signup"]',
    ];
    overlaySelectors.forEach(sel => {
        document.querySelectorAll(sel).forEach(el => el.remove());
    });
    document.body.classList.remove('modal-open');
    document.body.style.overflow = '';
    document.body.style.paddingRight = '';

    // ── 2. Extract table rows ─────────────────────────────────────────
    const rows = document.querySelectorAll('table tbody tr');
    const results = [];
    rows.forEach(row => {
        const cells = row.querySelectorAll('td');
        if (cells.length < 2) return;
        const s_no = cells[0].innerText.trim();
        const link = cells[1].querySelector('a');
        const company_name = link ? link.innerText.trim() : cells[1].innerText.trim();
        const company_url  = link ? (link.href || link.getAttribute('href') || '') : '';
        const product_name = cells[2] ? cells[2].innerText.trim() : '';
        if (company_name) {
            results.push({ s_no, company_name, company_url, product_name });
        }
    });
    return results;
}
"""

NEXT_PAGE_JS = """
() => {
    // Remove overlays first
    document.querySelectorAll('.modal-backdrop, .modal, [class*="modal"], [class*="popup"]')
        .forEach(el => el.remove());
    document.body.classList.remove('modal-open');
    document.body.style.overflow = '';

    // Find next button
    const selectors = [
        'li.page-item:not(.disabled) a[aria-label="Next"]',
        '.pagination li:not(.disabled) a[aria-label="Next"]',
        '.pagination a[aria-label="Next"]',
    ];
    for (const sel of selectors) {
        const el = document.querySelector(sel);
        if (el) {
            el.click();
            return 'clicked:' + sel;
        }
    }

    // Fallback: find the » or > symbol in pagination links
    const allLinks = document.querySelectorAll('.pagination a, ul.pagination a');
    for (const a of allLinks) {
        const txt = a.innerText.trim();
        if (txt === '»' || txt === '>' || txt.toLowerCase() === 'next') {
            const li = a.closest('li');
            if (!li || !li.className.includes('disabled')) {
                a.click();
                return 'clicked:fallback:' + txt;
            }
        }
    }
    return 'not_found';
}
"""

IS_LAST_PAGE_JS = """
() => {
    const allLinks = document.querySelectorAll('.pagination a, ul.pagination a');
    for (const a of allLinks) {
        const txt = a.innerText.trim();
        if (txt === '»' || txt === '>' || txt.toLowerCase() === 'next') {
            const li = a.closest('li');
            if (li && li.className.includes('disabled')) return true;
        }
    }
    // If no next-like link exists at all, also last page
    return false;
}
"""


def scrape_tradeimex(
    url: str,
    headless: bool = True,
    max_pages: int | None = None,
    page_delay: float = 2.0,
) -> list[dict]:
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        raise SystemExit(
            "Playwright not installed.\n"
            "Run:  pip install playwright && playwright install chromium"
        )

    records: list[dict] = []
    seen: set[str] = set()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )

        # Block images/fonts/ads to speed up and reduce popup triggers
        context.route(
            "**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,ttf,eot}",
            lambda r: r.abort()
        )
        # Block known ad/tracking domains that often inject popups
        context.route("**/*google-analytics*", lambda r: r.abort())
        context.route("**/*googletagmanager*", lambda r: r.abort())
        context.route("**/*doubleclick*", lambda r: r.abort())

        page = context.new_page()
        page.on("dialog", lambda d: d.dismiss())

        logger.info(f"Opening {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)

        # Give JS a moment to render the initial table
        time.sleep(2.0)

        page_num = 1

        while True:
            if max_pages and page_num > max_pages:
                logger.info(f"Reached max_pages={max_pages}, stopping.")
                break

            logger.info(f"Scraping page {page_num} (via JS DOM)...")

            # Wait for table to exist in DOM
            try:
                page.wait_for_selector("table tbody tr", timeout=10_000)
            except PWTimeout:
                logger.warning(f"Table not in DOM on page {page_num} — stopping.")
                break

            # Extract data + nuke overlays in one JS call
            rows: list[dict] = page.evaluate(EXTRACT_AND_CLEAN_JS)

            page_added = 0
            for row in rows:
                name = row.get("company_name", "").strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                records.append({
                    "s_no": row.get("s_no", ""),
                    "company_name": name,
                    "company_url": row.get("company_url", ""),
                    "product_name": row.get("product_name", ""),
                    "page": page_num,
                })
                page_added += 1

            logger.info(f"  Page {page_num}: +{page_added} (total: {len(records)})")

            if page_added == 0 and page_num > 1:
                logger.warning("  Zero rows extracted — popup may still be blocking. Check with --headless false")

            # Check if this is the last page
            is_last = page.evaluate(IS_LAST_PAGE_JS)
            if is_last:
                logger.info("Last page reached — done.")
                break

            # Click next page via JS (bypasses any overlay)
            result = page.evaluate(NEXT_PAGE_JS)
            logger.info(f"  Next page click: {result}")

            if result == "not_found":
                logger.info("No next button found — done.")
                break

            # Wait for new content to load
            try:
                page.wait_for_load_state("networkidle", timeout=15_000)
            except PWTimeout:
                pass  # networkidle can be flaky; just sleep instead
            time.sleep(page_delay)

            page_num += 1

        browser.close()

    logger.info(f"Scraping complete. {len(records)} companies collected.")
    return records


def save_results(records: list[dict], slug: str) -> tuple[Path, Path]:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    json_path = OUTPUT_DIR / f"{slug}_{timestamp}.json"
    csv_path  = OUTPUT_DIR / f"{slug}_{timestamp}.csv"

    json_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    if records:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(records[0].keys()))
            writer.writeheader()
            writer.writerows(records)

    logger.info(f"Saved: {json_path}")
    logger.info(f"Saved: {csv_path}")
    return json_path, csv_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="https://www.tradeimex.in/company/customs-data/vietnam-drugs-importer")
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument("--headless", type=lambda x: x.lower() != "false", default=True)
    parser.add_argument("--delay", type=float, default=2.0)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    records = scrape_tradeimex(
        url=args.url,
        headless=args.headless,
        max_pages=args.max_pages,
        page_delay=args.delay,
    )

    if not records:
        logger.warning("No data scraped.")
        return

    slug = args.url.rstrip("/").split("/")[-1]
    json_path, csv_path = save_results(records, slug)
    print(f"\nScraped {len(records)} companies.")
    print(f"JSON: {json_path}")
    print(f"CSV:  {csv_path}")


if __name__ == "__main__":
    main()
