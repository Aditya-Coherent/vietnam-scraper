import csv
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

all_contacts = []
seen = set()

for pattern in ["vnpca_revealed_contacts_*.csv", "all_revealed_contacts_*.csv"]:
    for p in sorted(OUTPUT_DIR.glob(pattern)):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                key = (r.get("contact_email", "").lower(), r.get("contact_name", "").lower())
                if key[0] and key not in seen:
                    seen.add(key)
                    all_contacts.append(r)

print(f"Total unique contacts: {len(all_contacts)}")
print(f"With email: {sum(1 for c in all_contacts if c.get('contact_email'))}")

if all_contacts:
    out = OUTPUT_DIR / "vietnam_pharma_contacts_FINAL.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_contacts[0].keys()))
        writer.writeheader()
        writer.writerows(all_contacts)
    print(f"Saved: {out}")

    print("\n--- All contacts ---")
    for c in all_contacts:
        line = f"{c['company_name'][:40]:<40} | {c['contact_name']:<25} | {c['contact_title'][:35]:<35} | {c['contact_email']}"
        import sys
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
