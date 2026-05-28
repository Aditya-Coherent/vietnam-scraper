"""
Search Vietnamese business directories for contact info on pharma companies.

Sources (in order of reliability):
  1. masothue.com     — Vietnam tax registry: phone + legal rep name (no email)
  2. yellowpages.vn   — Business directory: phone + email + contact name
  3. doanhnghiep.vn   — Enterprise registry: legal rep name only
  4. hotfrog.com.vn   — Business listings: phone + email (sparse)

Usage:
    python directory_scraper.py
    python directory_scraper.py --limit 20
"""
from __future__ import annotations

import argparse
import csv
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

import requests
from requests.exceptions import RequestException

logger = logging.getLogger(__name__)
OUTPUT_DIR = Path(__file__).parent / "output"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

GENERIC_EMAIL_PREFIXES = {
    "info", "contact", "admin", "support", "hello", "mail", "office",
    "sales", "marketing", "hr", "noreply", "no-reply", "webmaster",
    "reception", "feedback", "lienhe", "hotro", "cskh", "web", "infor",
    "postmaster", "help", "general", "billing", "enquiry",
}

def get(url: str, timeout: int = 8) -> str | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        if r.status_code == 200:
            return r.text
    except RequestException:
        pass
    return None

def clean_email(email: str) -> str | None:
    email = email.lower().strip()
    prefix = email.split("@")[0]
    domain = email.split("@")[-1]
    if prefix in GENERIC_EMAIL_PREFIXES:
        return None
    if not re.search(r"\.(com|net|org|vn|io|co|gov|edu|biz)(\.[a-z]{2})?$", domain):
        return None
    return email

def clean_phone(phone: str) -> str:
    return re.sub(r"[\s\-.()\+]", "", phone).strip()


# ── 1. MASOTHUE.COM ──────────────────────────────────────────────────────────
# Best for: phone + legal rep name. No email.

def search_masothue(name: str) -> dict:
    q = quote_plus(name)
    html = get(f"https://masothue.com/Search/?type=auto&q={q}")
    if not html:
        return {}

    # data-prefetch='/TAXCODE-slug' on result rows
    links = re.findall(r'data-prefetch=["\']?(/\d{10}[^"\'>\s]*)', html)
    if not links:
        return {}

    detail_url = "https://masothue.com" + links[0]
    time.sleep(0.4)
    html2 = get(detail_url)
    if not html2:
        return {}

    result = {"source_url": detail_url, "directory": "masothue.com"}

    # Phone: <span id="tel-full">...</span>
    m = re.search(r'id=["\']tel-full["\'][^>]*>([^<]+)<', html2)
    if m:
        result["phone"] = clean_phone(m.group(1))

    # Legal rep: itemprop="name" inside a person section
    m = re.search(r'itemprop=["\']name["\']><a[^>]+>([^<]+)</a>', html2)
    if m:
        result["representative"] = m.group(1).strip()

    # Address
    m = re.search(r'itemprop=["\']address["\'][^>]*>([^<]{10,150})<', html2)
    if m:
        result["address"] = re.sub(r'\s+', ' ', m.group(1)).strip()

    return result


# ── 2. YELLOWPAGES.VN ────────────────────────────────────────────────────────
# Best for: email + phone + contact name.

def search_yellowpages(name: str) -> dict:
    q = quote_plus(name)
    html = get(f"https://www.yellowpages.vn/search.asp?keyword={q}")
    if not html:
        return {}

    # Detail links: /lgs/ID/slug.html
    links = re.findall(r'href="(https?://www\.yellowpages\.vn/lgs/\d+/[^"]+\.html)"', html)
    if not links:
        return {}

    detail_url = links[0]
    time.sleep(0.4)
    html2 = get(detail_url)
    if not html2:
        return {}

    result = {"source_url": detail_url, "directory": "yellowpages.vn"}

    # Phone: href="tel:..."
    phones = re.findall(r'href="tel:([^"]+)"', html2)
    if phones:
        result["phone"] = clean_phone(phones[0])

    # Email: href="mailto:..."
    emails = re.findall(r'href="mailto:([^"?]+)"', html2)
    for e in emails:
        cleaned = clean_email(e)
        if cleaned:
            result["email"] = cleaned
            break

    # Contact name
    m = re.search(r'(?:T.n li.n h.|Contact)[^<]*</span>\s*<span[^>]*>\s*([^<]{3,60})<', html2, re.I)
    if m:
        result["representative"] = m.group(1).strip()

    return result


# ── 3. DOANHNGHIEP.VN ────────────────────────────────────────────────────────
# Best for: legal rep name only (no phone/email from registry).

def search_doanhnghiep(name: str) -> dict:
    q = quote_plus(name)
    html = get(f"https://doanhnghiep.vn/tim-kiem?q={q}")
    if not html:
        return {}

    # Next.js RSC chunks contain href="/dn/TAXCODE"
    tax_codes = re.findall(r'\\"/dn/([0-9]{10,13})', html)
    if not tax_codes:
        # Fallback: plain href
        tax_codes = re.findall(r'href=["\']?/dn/([0-9]{10,13})', html)
    if not tax_codes:
        return {}

    detail_url = f"https://doanhnghiep.vn/dn/{tax_codes[0]}"
    time.sleep(0.4)
    html2 = get(detail_url)
    if not html2:
        return {}

    result = {"source_url": detail_url, "directory": "doanhnghiep.vn"}

    # JSON-LD Person rep name
    m = re.search(r'"@type"\s*:\s*"Person".*?"name"\s*:\s*"([^"]+)"', html2, re.S)
    if m:
        result["representative"] = m.group(1).strip()

    # Address from JSON-LD
    m = re.search(r'"streetAddress"\s*:\s*"([^"]+)"', html2)
    if m:
        result["address"] = m.group(1).strip()

    return result


# ── 4. HOTFROG.COM.VN ────────────────────────────────────────────────────────
# Sparse but occasionally has email + phone.

def search_hotfrog(name: str) -> dict:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    html = get(f"https://www.hotfrog.com.vn/search/vn/{quote_plus(name)}")
    if not html:
        return {}

    links = re.findall(r'href="(/company/\d+)"', html)
    if not links:
        return {}

    detail_url = "https://www.hotfrog.com.vn" + links[0]
    time.sleep(0.4)
    html2 = get(detail_url)
    if not html2:
        return {}

    result = {"source_url": detail_url, "directory": "hotfrog.com.vn"}

    # JSON-LD phone
    m = re.search(r'"telephone"\s*:\s*"([^"]+)"', html2)
    if m:
        result["phone"] = clean_phone(m.group(1))

    # mailto email
    emails = re.findall(r'href="mailto:([^"?]+)"', html2)
    for e in emails:
        cleaned = clean_email(e)
        if cleaned:
            result["email"] = cleaned
            break

    return result


# ── LOOKUP ORCHESTRATOR ───────────────────────────────────────────────────────

SCRAPERS = [
    search_masothue,
    search_yellowpages,
    search_doanhnghiep,
    search_hotfrog,
]

def lookup_company(company: dict) -> dict | None:
    name    = company.get("company_name", "").strip()
    name_vn = company.get("company_name_vn", "").strip()

    merged = {}
    sources_hit = []

    for scraper in SCRAPERS:
        try:
            res = scraper(name)
            if not res and name_vn and name_vn != name:
                res = scraper(name_vn)
        except Exception as e:
            logger.debug(f"  {scraper.__name__} error for '{name}': {e}")
            res = {}

        if res:
            sources_hit.append(res.get("directory", "?"))
            for k, v in res.items():
                if v and k not in merged:
                    merged[k] = v

        # Stop once we have both phone and email
        if merged.get("phone") and merged.get("email"):
            break

        time.sleep(0.15)

    if not merged or (not merged.get("phone") and not merged.get("email") and not merged.get("representative")):
        return None

    return {
        "company_name":    name,
        "company_name_vn": name_vn,
        "representative":  merged.get("representative", ""),
        "phone":           merged.get("phone", ""),
        "email":           merged.get("email", ""),
        "address":         merged.get("address", company.get("address", "")),
        "directory":       ", ".join(sources_hit),
        "source_url":      merged.get("source_url", ""),
        "company_type":    company.get("type", ""),
        "original_source": company.get("source", ""),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit",   type=int, default=None)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    master_path = sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1]
    master = list(csv.DictReader(open(master_path, encoding="utf-8-sig")))

    # Skip companies that already have personal contacts
    final_path = OUTPUT_DIR / "vietnam_pharma_contacts_FINAL.csv"
    covered: set[str] = set()
    if final_path.exists():
        for r in csv.DictReader(open(final_path, encoding="utf-8-sig")):
            covered.add(r["company_name"].strip().lower())

    targets = []
    for r in master:
        name_lower = r["company_name"].strip().lower()
        if name_lower in covered:
            continue
        # Skip if already has BOTH phone + email (VNPCA companies)
        if r.get("phone", "").strip() and r.get("email", "").strip():
            continue
        targets.append(r)

    if args.limit:
        targets = targets[:args.limit]

    logger.info(f"Companies to look up: {len(targets)}")

    results: list[dict] = []
    completed = 0

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(lookup_company, c): c for c in targets}
        for future in as_completed(futures):
            completed += 1
            company = futures[future]
            name = company["company_name"][:48]
            try:
                r = future.result()
            except Exception as e:
                logger.warning(f"[{completed}/{len(targets)}] ERROR {name}: {e}")
                r = None

            if r:
                results.append(r)
                logger.info(f"[{completed}/{len(targets)}] FOUND {name:<48} | rep={r.get('representative','')[:20]} | ph={r.get('phone','')} | em={r.get('email','')} | via {r.get('directory','')}")
            else:
                logger.info(f"[{completed}/{len(targets)}] none  {name}")

    logger.info(f"\nDone. Found data for {len(results)}/{len(targets)} companies.")

    if not results:
        logger.warning("No results found.")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_path  = OUTPUT_DIR / f"directory_contacts_{timestamp}.csv"

    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    has_email = sum(1 for r in results if r.get("email"))
    has_phone = sum(1 for r in results if r.get("phone"))
    has_rep   = sum(1 for r in results if r.get("representative"))

    print(f"\nFound data for {len(results)} companies:")
    print(f"  With email:    {has_email}")
    print(f"  With phone:    {has_phone}")
    print(f"  With rep name: {has_rep}")
    print(f"  CSV: {out_path}")


if __name__ == "__main__":
    main()
