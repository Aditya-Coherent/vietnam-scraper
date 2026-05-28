"""
Email finder using SearXNG + Redis job queue + 10 workers.

Architecture:
  - enqueue_jobs()  : pushes all company names into Redis list (pharma:jobs)
  - worker()        : pulls jobs round-robin, runs 5 search queries per company,
                      extracts personal emails from results, saves to Redis hash
  - save_results()  : dumps Redis results to CSV

Usage:
    python searxng_email_finder.py --enqueue   # load jobs into Redis
    python searxng_email_finder.py --run       # start 10 workers
    python searxng_email_finder.py --save      # dump results to CSV
    python searxng_email_finder.py --all       # do all three steps
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import redis
import requests

logger = logging.getLogger(__name__)

OUTPUT_DIR   = Path(__file__).parent / "output"
SEARXNG_URL  = "http://localhost:8888/search"
REDIS_HOST   = "localhost"
REDIS_PORT   = 6379
JOBS_KEY     = "pharma:jobs"
RESULTS_KEY  = "pharma:results"
DONE_KEY     = "pharma:done"

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.I)

GENERIC_PREFIXES = {
    "info", "contact", "admin", "support", "hello", "mail", "office",
    "sales", "marketing", "hr", "noreply", "no-reply", "webmaster",
    "reception", "feedback", "lienhe", "hotro", "cskh", "web", "infor",
    "postmaster", "help", "general", "billing", "enquiry", "media",
    "press", "privacy", "careers", "jobs",
}

def is_personal(email: str) -> bool:
    prefix = email.split("@")[0].lower()
    domain = email.split("@")[-1].lower()
    if prefix in GENERIC_PREFIXES:
        return False
    if not re.search(r"\.(com|net|org|vn|io|co|gov|edu|biz)(\.[a-z]{2})?$", domain):
        return False
    # Must look personal: has dot, or short abbreviation (initials)
    if "." not in prefix and len(prefix) > 12:
        return False
    return True

def make_queries(company_name: str) -> list[str]:
    """Generate 5 search queries per company targeting personal emails."""
    n = company_name
    # Shorten long names
    short = re.sub(r"\b(joint stock company|jsc|co\.,? ?ltd|tnhh|corporation|corp|limited|llc)\b", "", n, flags=re.I).strip(" .,")
    return [
        f'"{short}" email "@" import procurement Vietnam',
        f'"{short}" "import manager" OR "procurement manager" OR "general director" contact',
        f'site:linkedin.com "{short}" Vietnam import',
        f'"{short}" Vietnam pharma contact email director',
        f'"{short}" "@{_guess_domain(n)}"',
    ]

def _guess_domain(name: str) -> str:
    """Guess likely email domain from company name."""
    n = name.lower()
    n = re.sub(r"[^a-z0-9\s]", "", n)
    words = [w for w in n.split() if w not in
             {"company","joint","stock","co","ltd","tnhh","pharma","pharmaceutical",
              "vietnam","viet","nam","medical","import","export","trading","the","and","of"}]
    slug = "".join(words[:2])
    return f"{slug}.com.vn"

def search(query: str, retries: int = 2) -> list[dict]:
    for attempt in range(retries + 1):
        try:
            r = requests.get(
                SEARXNG_URL,
                params={"q": query, "format": "json", "categories": "general"},
                timeout=12,
            )
            if r.status_code == 200:
                return r.json().get("results", [])
        except Exception:
            pass
        if attempt < retries:
            time.sleep(1.5)
    return []

def extract_emails_from_results(results: list[dict]) -> list[str]:
    found = set()
    for r in results:
        text = " ".join([
            r.get("url", ""),
            r.get("title", ""),
            r.get("content", ""),
        ])
        for e in EMAIL_RE.findall(text):
            if is_personal(e.lower()):
                found.add(e.lower())
    return list(found)

def worker(worker_id: int, rc: redis.Redis) -> None:
    logger.info(f"Worker {worker_id} started")
    while True:
        # BLPOP blocks until a job is available (timeout=5s)
        job = rc.blpop(JOBS_KEY, timeout=5)
        if not job:
            logger.info(f"Worker {worker_id}: no more jobs, exiting")
            break

        _, company_json = job
        company = json.loads(company_json)
        name = company["company_name"]

        # Skip if already done
        if rc.hexists(DONE_KEY, name):
            continue

        queries = make_queries(name)
        all_emails = []

        for q in queries:
            results = search(q)
            emails = extract_emails_from_results(results)
            all_emails.extend(emails)
            time.sleep(0.4)  # polite delay between queries

        # Deduplicate
        all_emails = list(dict.fromkeys(all_emails))

        result = {
            "company_name":    name,
            "company_name_vn": company.get("company_name_vn", ""),
            "emails_found":    ", ".join(all_emails),
            "email_count":     len(all_emails),
            "queries_run":     len(queries),
        }

        rc.hset(RESULTS_KEY, name, json.dumps(result))
        rc.hset(DONE_KEY, name, "1")

        status = f"Worker {worker_id} | {name[:45]} | found: {all_emails}"
        if all_emails:
            logger.info(status)
        else:
            logger.debug(status)


def enqueue_jobs(rc: redis.Redis) -> int:
    master_path = sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_CLEAN_*.csv"))[-1]
    rows = list(csv.DictReader(open(master_path, encoding="utf-8-sig")))

    # Skip companies already done
    done = rc.hkeys(DONE_KEY)
    done_set = {k if isinstance(k, str) else k.decode() for k in done}

    # Skip companies that already have personal contact emails
    final_path = OUTPUT_DIR / "vietnam_pharma_CLEAN_FINAL_20260527.csv"
    has_email = set()
    if final_path.exists():
        for r in csv.DictReader(open(final_path, encoding="utf-8-sig")):
            if r.get("contact_email", "").strip():
                has_email.add(r["company_name"].strip())

    enqueued = 0
    for r in rows:
        name = r["company_name"].strip()
        if name in done_set or name in has_email:
            continue
        rc.rpush(JOBS_KEY, json.dumps({"company_name": name, "company_name_vn": r.get("company_name_vn","")}))
        enqueued += 1

    logger.info(f"Enqueued {enqueued} jobs (skipped {len(done_set)} done, {len(has_email)} already have email)")
    return enqueued


def save_results(rc: redis.Redis) -> None:
    all_results = rc.hgetall(RESULTS_KEY)
    rows = []
    for _, v in all_results.items():
        v = v if isinstance(v, str) else v.decode()
        r = json.loads(v)
        if r.get("email_count", 0) > 0:
            rows.append(r)

    rows.sort(key=lambda x: -x["email_count"])

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_path = OUTPUT_DIR / f"searxng_emails_{timestamp}.csv"

    if rows:
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    total_processed = rc.hlen(DONE_KEY)
    total_with_email = len(rows)
    total_emails = sum(r["email_count"] for r in rows)

    print(f"\nTotal companies processed: {total_processed}")
    print(f"Companies with emails found: {total_with_email}")
    print(f"Total personal emails: {total_emails}")
    if rows:
        print(f"CSV: {out_path}")
        print(f"\nTop results:")
        for r in rows[:20]:
            print(f"  {r['company_name'][:45]:<45} | {r['emails_found'][:60]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--enqueue", action="store_true")
    parser.add_argument("--run",     action="store_true")
    parser.add_argument("--save",    action="store_true")
    parser.add_argument("--all",     action="store_true")
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [W%(thread)d] %(message)s")

    rc = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    rc.ping()

    do_enqueue = args.enqueue or args.all
    do_run     = args.run     or args.all
    do_save    = args.save    or args.all

    if do_enqueue:
        n = enqueue_jobs(rc)
        print(f"Jobs in queue: {n}")

    if do_run:
        queue_len = rc.llen(JOBS_KEY)
        logger.info(f"Starting {args.workers} workers on {queue_len} jobs")
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(worker, i+1, rc) for i in range(args.workers)]
            for f in as_completed(futures):
                try:
                    f.result()
                except Exception as e:
                    logger.error(f"Worker error: {e}")

    if do_save:
        save_results(rc)


if __name__ == "__main__":
    main()
