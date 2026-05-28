import csv, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

master = list(csv.DictReader(open(sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1], encoding="utf-8-sig")))
contacts = list(csv.DictReader(open(OUTPUT_DIR / "vietnam_pharma_contacts_FINAL.csv", encoding="utf-8-sig")))

covered = {r["company_name"].strip().lower() for r in contacts}

missing = [r for r in master if r["company_name"].strip().lower() not in covered]
has_company_email = [r for r in missing if r.get("email","").strip()]
no_anything = [r for r in missing if not r.get("email","").strip()]

print(f"Total companies:        {len(master)}")
print(f"Have personal contact:  {len(covered)}")
print(f"Missing - have company email: {len(has_company_email)}")
print(f"Missing - nothing at all:     {len(no_anything)}")
print(f"\nNeed directory scraping: {len(missing)}")
