"""Re-enqueue any companies that are not yet done back into the Redis queue."""
import redis, json, csv
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"
rc = redis.Redis(host="localhost", port=6379, decode_responses=True)

# Clear existing queue to avoid duplicates
rc.delete("pharma:jobs")

master_path = sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_CLEAN_*.csv"))[-1]
rows = list(csv.DictReader(open(master_path, encoding="utf-8-sig")))

done_set = set(rc.hkeys("pharma:done"))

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
    rc.rpush("pharma:jobs", json.dumps({"company_name": name, "company_name_vn": r.get("company_name_vn", "")}))
    enqueued += 1

print(f"Done (skip): {len(done_set)}")
print(f"Has email (skip): {len(has_email)}")
print(f"Re-queued: {enqueued}")
print(f"Queue length: {rc.llen('pharma:jobs')}")
