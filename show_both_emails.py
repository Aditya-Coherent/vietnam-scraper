import csv, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"
rows = list(csv.DictReader(open(OUTPUT_DIR / "vietnam_pharma_ULTIMATE_20260527.csv", encoding="utf-8-sig")))

both = [r for r in rows if r.get("company_email") and r.get("contact_email")
        and r["company_email"] != r["contact_email"]]

print(f"Companies with BOTH company email AND personal email: {len(both)}\n")
print(f"{'Company':<40} {'Company Email':<32} {'Personal Email':<32} {'Contact Name'}")
print("-" * 130)
for r in both[:20]:
    line = (
        f"{r['company_name'][:39]:<40} "
        f"{r['company_email'][:31]:<32} "
        f"{r['contact_email'][:31]:<32} "
        f"{r['contact_name'][:25]}"
    )
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))
