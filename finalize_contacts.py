"""
Clean website-scraped contacts and merge everything into one final CSV.
Removes remaining generic/junk emails that slipped through the scraper filter.
"""
import csv, re, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

# Additional junk prefixes to drop post-scrape
JUNK_PREFIXES = {
    "cskh", "lienhe", "hotro", "web", "dna", "vcp", "htp", "xq",
    "pv", "adr", "infor", "docmed", "email", "lotus", "bepharco.vietnam",
    "pymepharco.office",
}
JUNK_PATTERNS = [
    r"^email@example",       # placeholder
    r"^u003e",               # HTML entity artifact
    r"^\s*%20",              # URL-encoded space prefix
    r"^o@",                  # single letter
    r"\.png$|\.jpg$|\.gif$", # image filenames
]

def is_junk(email: str) -> bool:
    prefix = email.split("@")[0].lower().lstrip()
    if prefix in JUNK_PREFIXES:
        return True
    for pat in JUNK_PATTERNS:
        if re.search(pat, email, re.I):
            return True
    return False

def load_csv(path) -> list[dict]:
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

# Load all contact sources
apollo_vnpca = load_csv(sorted(OUTPUT_DIR.glob("vnpca_revealed_contacts_*.csv"))[-1])
apollo_all   = load_csv(sorted(OUTPUT_DIR.glob("all_revealed_contacts_*.csv"))[-1])
website      = load_csv(sorted(OUTPUT_DIR.glob("website_contacts_*.csv"))[-1])

# Normalise website rows to same schema as apollo rows
def normalise_website(r: dict) -> dict:
    return {
        "company_name":      r.get("company_name", ""),
        "company_address":   "",
        "company_phone":     r.get("company_phone", ""),
        "company_email":     "",
        "company_website":   r.get("company_website", ""),
        "contact_name":      r.get("contact_name", ""),
        "contact_first_name": "",
        "contact_last_name":  "",
        "contact_title":     "",
        "contact_email":     r.get("contact_email", ""),
        "contact_phone":     "",
        "contact_linkedin":  "",
        "contact_seniority": "",
        "contact_city":      "",
        "source":            "website scrape",
    }

all_rows = apollo_vnpca + apollo_all + [normalise_website(r) for r in website]

# Deduplicate by email, clean junk, skip no-email rows
seen_emails: set[str] = set()
clean: list[dict] = []

for r in all_rows:
    email = r.get("contact_email", "").strip().lower().lstrip("%20 ")
    r["contact_email"] = email
    if not email:
        continue
    if is_junk(email):
        continue
    if email in seen_emails:
        continue
    seen_emails.add(email)
    clean.append(r)

# Save
out_path = OUTPUT_DIR / "vietnam_pharma_contacts_FINAL.csv"
fieldnames = list(clean[0].keys())
with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(clean)

print(f"Total clean contacts: {len(clean)}")
print(f"Saved: {out_path}")
print()

# Print summary table
print(f"{'Company':<42} {'Email':<38} {'Name':<25} {'Title'}")
print("-" * 130)
for r in clean:
    line = f"{r['company_name'][:41]:<42} {r['contact_email'][:37]:<38} {r['contact_name'][:24]:<25} {r['contact_title'][:35]}"
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))
