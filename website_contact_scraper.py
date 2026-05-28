"""
Scrape contact pages of pharma companies to extract personal emails and names.
Skips generic info@, contact@, admin@, etc.

Usage:
    python website_contact_scraper.py
    python website_contact_scraper.py --limit 10   # test

Output:
    output/website_contacts_YYYYMMDD_HHMM.csv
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
from urllib.parse import urljoin, urlparse

import requests
from requests.exceptions import RequestException

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent / "output"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}

# Generic/role emails to discard — not personal
GENERIC_PREFIXES = {
    "info", "contact", "admin", "support", "hello", "mail", "office",
    "sales", "marketing", "hr", "careers", "jobs", "noreply", "no-reply",
    "webmaster", "postmaster", "help", "enquiry", "enquiries", "general",
    "reception", "feedback", "media", "press", "pr", "legal", "privacy",
    "billing", "accounts", "accounting", "finance", "purchase", "purchasing",
}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.I)

# Contact page URL patterns to try
CONTACT_PATHS = [
    "/contact", "/contact-us", "/contacts", "/lien-he", "/lien_he",
    "/about/contact", "/en/contact", "/en/contact-us",
    "/about-us", "/about", "/gioi-thieu", "/ve-chung-toi",
    "/company/contact", "/company", "/who-we-are",
    "/team", "/our-team", "/leadership", "/management",
    "/ban-lanh-dao", "/nhan-su", "/doi-ngu",
    "/en/about-us", "/en/about", "/en/company",
    "/vi/lien-he", "/vi/gioi-thieu",
]

MAILTO_RE = re.compile(r'href=["\']mailto:([^"\'?\s]+)', re.I)

# Name patterns near emails — look for Vietnamese/Western name patterns
# We extract text around each email and try to identify a person name
NAME_CONTEXT_RE = re.compile(
    r"(?:(?:Mr|Ms|Mrs|Dr|Prof)\.?\s+)?([A-ZÁÀẢÃẠĂẮẶẦẤỔỘỒỐỢỜỚỠỞỞÒÓỌÕÔÊẾỀỆỂỄÈÉẸẼÉÌÍỊỈĨÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐĐ][a-záàảãạăắặầấổộồốợờớỡởởòóọõôêếềệểễèéẹẽéìíịỉĩùúụủũưừứựửữỳýỵỷỹđ]+(?:\s+[A-ZÁÀẢÃẠĂẮẶẦẤỔỘỒỐỢỜỚỠỞỞÒÓỌÕÔÊẾỀỆỂỄÈÉẸẼÉÌÍỊỈĨÙÚỤỦŨƯỪỨỰỬỮỲÝỴỶỸĐĐ][a-záàảãạăắặầấổộồốợờớỡởởòóọõôêếềệểễèéẹẽéìíịỉĩùúụủũưừứựửữỳýỵỷỹđ]+){1,4})",
    re.UNICODE,
)


def is_personal_email(email: str) -> bool:
    # Must be a valid-looking email domain (not image filenames like asset-1@4x.png)
    domain = email.split("@")[-1].lower()
    if not re.search(r"\.(com|net|org|vn|io|co|gov|edu|info|biz|us|uk|de|fr|jp|kr|au|sg|th|ph|id|my)(\.[a-z]{2})?$", domain):
        return False

    prefix = email.split("@")[0].lower()
    # Strip numbers at end (john.doe1 is still personal)
    prefix_clean = re.sub(r"\d+$", "", prefix)
    if prefix_clean in GENERIC_PREFIXES:
        return False

    # Must look like a personal email — either has a dot (first.last@) or
    # is a short abbreviation pattern like initials (tamnv, hienntt, etc.)
    # Reject: single dictionary words without dots (vpcty, domesco, hanoi, etc.)
    if "." not in prefix:
        # Allow short abbreviation-style (2-8 chars, mix of letters) like "tamnv", "hienntt"
        # Reject long single words that look like company/department names
        if len(prefix_clean) > 9 or re.fullmatch(r"[a-z]+", prefix_clean) and len(prefix_clean) > 6:
            return False

    return True


def extract_emails_from_html(html: str) -> list[str]:
    emails: set[str] = set()
    # mailto: links (most reliable — site owners put real emails here)
    for e in MAILTO_RE.findall(html):
        e = e.lower().strip()
        if "@" in e:
            emails.add(e)
    # Plain text emails
    for e in EMAIL_RE.findall(html):
        emails.add(e.lower())
    return [e for e in emails if is_personal_email(e)]


def get_page(url: str, timeout: int = 7) -> str | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        if r.status_code == 200:
            return r.text
    except RequestException:
        pass
    return None


def find_contact_pages(base_url: str) -> list[str]:
    """Return list of URLs to try: homepage + guessed contact paths."""
    parsed = urlparse(base_url)
    root = f"{parsed.scheme}://{parsed.netloc}"
    urls = [base_url]
    for path in CONTACT_PATHS:
        urls.append(root + path)
    return urls


def extract_name_near_email(text: str, email: str) -> str:
    """Try to find a person's name within 300 chars before/after the email."""
    idx = text.lower().find(email.lower())
    if idx == -1:
        return ""
    snippet = text[max(0, idx - 300): idx + 300]
    # Strip HTML tags
    snippet = re.sub(r"<[^>]+>", " ", snippet)
    snippet = re.sub(r"\s+", " ", snippet)
    names = NAME_CONTEXT_RE.findall(snippet)
    # Return the first plausible name (2+ words, not a generic label)
    for name in names:
        words = name.strip().split()
        if 2 <= len(words) <= 5:
            return name.strip()
    return ""


def scrape_company(company: dict) -> list[dict]:
    base_url = company.get("website", "").strip().rstrip("/")
    if not base_url:
        return []

    company_name = company.get("company_name", "").strip()
    found_emails: dict[str, str] = {}  # email -> name

    urls_to_try = find_contact_pages(base_url)

    for url in urls_to_try:
        html = get_page(url)
        if not html:
            continue

        # Decode HTML entities minimally
        text = re.sub(r"&#64;", "@", html)
        text = re.sub(r"\[at\]|\(at\)", "@", text, flags=re.I)
        text = re.sub(r"\[dot\]|\(dot\)", ".", text, flags=re.I)

        emails = extract_emails_from_html(html)
        for email in emails:
            if email not in found_emails:
                # Use raw html for name context (before stripping tags)
                name = extract_name_near_email(re.sub(r"<[^>]+>", " ", html), email)
                found_emails[email] = name

        time.sleep(0.5)

    results = []
    for email, name in found_emails.items():
        results.append({
            "company_name":    company_name,
            "company_website": base_url,
            "company_phone":   company.get("phone", ""),
            "contact_name":    name,
            "contact_email":   email,
            "source":          "website scrape",
        })

    return results


def scrape_company_threaded(args_tuple):
    company, delay = args_tuple
    result = scrape_company(company)
    time.sleep(delay)
    return company.get("company_name", ""), result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--delay", type=float, default=1.0)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    master_path = sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1]
    logger.info(f"Loading: {master_path}")

    companies = []
    with open(master_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("website", "").strip():
                companies.append(r)

    if args.limit:
        companies = companies[:args.limit]

    logger.info(f"Companies with websites: {len(companies)}")

    all_contacts: list[dict] = []
    completed = 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(scrape_company, c): c for c in companies}
        for future in as_completed(futures):
            company = futures[future]
            completed += 1
            name = company.get("company_name", "")[:50]
            try:
                contacts = future.result()
            except Exception as e:
                logger.warning(f"Error scraping {name}: {e}")
                contacts = []

            if contacts:
                logger.info(f"[{completed}/{len(companies)}] {name} — {len(contacts)} email(s): {[c['contact_email'] for c in contacts]}")
                all_contacts.extend(contacts)
            else:
                logger.info(f"[{completed}/{len(companies)}] {name} — none")

    logger.info(f"\nDone. {len(all_contacts)} personal contacts from {len(companies)} websites.")

    if not all_contacts:
        logger.warning("No contacts found.")
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    csv_path  = OUTPUT_DIR / f"website_contacts_{timestamp}.csv"

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_contacts[0].keys()))
        writer.writeheader()
        writer.writerows(all_contacts)

    has_name = sum(1 for c in all_contacts if c.get("contact_name"))
    print(f"\nPersonal emails found: {len(all_contacts)}")
    print(f"With name identified:  {has_name}")
    print(f"CSV: {csv_path}")


if __name__ == "__main__":
    main()
