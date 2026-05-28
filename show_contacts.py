import csv, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"
rows = list(csv.DictReader(open(OUTPUT_DIR / "vietnam_pharma_ULTIMATE_20260527.csv", encoding="utf-8-sig")))

# Show 20 rows that have the most info
scored = []
for r in rows:
    score = (
        bool(r.get("contact_email")) * 4 +
        bool(r.get("legal_representative")) * 2 +
        bool(r.get("company_phone")) * 1 +
        bool(r.get("company_email")) * 1
    )
    scored.append((score, r))

scored.sort(key=lambda x: -x[0])

print(f"{'Company':<40} {'Legal Rep':<25} {'Rep Title':<22} {'Phone':<14} {'Company Email':<30} {'Personal Email':<30}")
print("-" * 165)
for _, r in scored[:25]:
    line = (
        f"{r['company_name'][:39]:<40} "
        f"{r['legal_representative'][:24]:<25} "
        f"{r['representative_position'][:21]:<22} "
        f"{r['company_phone'][:13]:<14} "
        f"{r['company_email'][:29]:<30} "
        f"{r['contact_email'][:29]:<30}"
    )
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))
