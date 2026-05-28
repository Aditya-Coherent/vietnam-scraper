"""
Build clean master — VNPCA + clean DAV only.
Removes: TradeImex, foreign manufacturers, hospitals, non-pharma.
"""
import csv, re, sys
from pathlib import Path
from collections import Counter

OUTPUT_DIR = Path(__file__).parent / "output"

master = list(csv.DictReader(open(
    sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1],
    encoding="utf-8-sig"
)))

FOREIGN_INDICATORS = [
    "ltd.", "co., ltd", "pvt", "pte.", "s.a.", "gmbh", "s.r.o", "a/s",
    "inc.", "corp.", "plc", "llc", "b.v.", "n.v.", " ag ", " kg ",
]
FOREIGN_COUNTRIES = [
    "india", "korea", "japan", "china", "germany", "france", "usa",
    "thailand", "singapore", "taiwan", "indonesia", "malaysia", "pakistan",
    "hungary", "poland", "czech", "slovak", "switzerland", "australia",
    "belgium", "netherlands", "denmark", "sweden", "spain", "italy",
    "philippines", "phils",
]
HOSPITAL_KW = [
    "hospital", "bệnh viện", "clinic", "benh vien", "oncology", "cancer",
    "lung central", "trung tâm y tế",
]

def should_remove(r: dict) -> tuple[bool, str]:
    source = r.get("source", "")
    name = r["company_name"].strip()
    nl = name.lower()

    if "TradeImex" in source:
        return True, "tradeimex"

    if any(kw in nl for kw in HOSPITAL_KW):
        return True, "hospital/non-pharma"

    # For DAV companies: remove clear foreign manufacturers
    if "DAV" in source:
        is_vn = (nl.startswith("công ty") or nl.startswith("cong ty")
                 or nl.startswith("chi nhánh") or nl.startswith("chi nhanh")
                 or "việt nam" in nl or "vietnam" in nl or "viet nam" in nl)
        if not is_vn:
            has_foreign_suffix = any(kw in nl for kw in FOREIGN_INDICATORS)
            has_foreign_country = any(kw in nl for kw in FOREIGN_COUNTRIES)
            if has_foreign_suffix or has_foreign_country:
                return True, "foreign manufacturer"

    return False, ""

keeps = []
removed = []

for r in master:
    drop, reason = should_remove(r)
    if drop:
        removed.append((reason, r["company_name"]))
    else:
        keeps.append(r)

print(f"Original: {len(master)}")
print(f"Removed:  {len(removed)}")
print(f"Clean:    {len(keeps)}")
print()
by_reason = Counter(reason for reason, _ in removed)
for reason, n in by_reason.most_common():
    print(f"  {n:3d}  {reason}")

print(f"\nBy source:")
c = Counter(r["source"] for r in keeps)
for src, n in c.most_common():
    sys.stdout.buffer.write(f"  {n:4d}  {src}\n".encode("utf-8"))

# Save clean master
out_master = OUTPUT_DIR / "vietnam_pharma_importers_CLEAN_20260527.csv"
with open(out_master, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=list(keeps[0].keys()))
    writer.writeheader()
    writer.writerows(keeps)
print(f"\nClean master: {out_master}")

# Now rebuild the ultimate CSV with only clean companies
# Load all contact data
dir_contacts = {}
dir_path = sorted(OUTPUT_DIR.glob("directory_contacts_*.csv"))
if dir_path:
    for r in csv.DictReader(open(dir_path[-1], encoding="utf-8-sig")):
        dir_contacts[r["company_name"].strip()] = r

personal = {}
for path in (list(OUTPUT_DIR.glob("vnpca_revealed_contacts_*.csv")) +
             list(OUTPUT_DIR.glob("all_revealed_contacts_*.csv")) +
             list(OUTPUT_DIR.glob("website_contacts_*.csv"))):
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        cname = r.get("company_name","").strip()
        email = r.get("contact_email","").strip().lower()
        if not email or email in ("email@example.com", "asset-1@4x.png"):
            continue
        # Skip obvious junk
        prefix = email.split("@")[0]
        if prefix in {"lienhe","cskh","hotro","web","infor","dna","vcp","htp","xq","pv","adr","docmed","lotus","pymepharco.office","csc","cnhn","cntg","cntv","cnkh","cnag","cnth","cndn","cnct","cndl","cnna","cnhcm"}:
            continue
        personal.setdefault(cname, [])
        if not any(c["contact_email"] == email for c in personal[cname]):
            r["contact_email"] = email
            personal[cname].append(r)

rows = []
for r in keeps:
    name = r["company_name"].strip()
    d = dir_contacts.get(name, {})

    row = {
        "company_name":            name,
        "company_name_vn":         r.get("company_name_vn",""),
        "type":                    r.get("type",""),
        "address":                 r.get("address","") or d.get("address",""),
        "company_phone":           r.get("phone","") or d.get("phone",""),
        "company_email":           r.get("email","") or d.get("email",""),
        "company_website":         r.get("website",""),
        "legal_representative":    r.get("representative","") or d.get("representative",""),
        "representative_position": r.get("representative_position",""),
        "drug_count":              r.get("drug_count",""),
        "source":                  r.get("source",""),
        "contact_name":            "",
        "contact_title":           "",
        "contact_email":           "",
        "contact_phone":           "",
        "contact_linkedin":        "",
        "contact_name_2":          "",
        "contact_title_2":         "",
        "contact_email_2":         "",
    }

    contacts = personal.get(name, [])
    for i, c in enumerate(contacts[:2]):
        sfx = "" if i == 0 else "_2"
        row[f"contact_name{sfx}"]    = c.get("contact_name","") or c.get("name","")
        row[f"contact_title{sfx}"]   = c.get("contact_title","") or c.get("title","")
        row[f"contact_email{sfx}"]   = c.get("contact_email","")
        if sfx == "":
            row["contact_phone"]    = c.get("contact_phone","")
            row["contact_linkedin"] = c.get("contact_linkedin","")

    rows.append(row)

out_clean = OUTPUT_DIR / "vietnam_pharma_CLEAN_FINAL_20260527.csv"
fieldnames = list(rows[0].keys())
with open(out_clean, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)

has_personal  = sum(1 for r in rows if r.get("contact_email"))
has_comp_info = sum(1 for r in rows if r.get("company_phone") or r.get("company_email"))
has_rep       = sum(1 for r in rows if r.get("legal_representative"))

print(f"\n{'='*50}")
print(f"CLEAN FINAL CSV: {len(rows)} companies")
print(f"  Personal contact email:  {has_personal}")
print(f"  Company phone or email:  {has_comp_info}")
print(f"  Legal rep name:          {has_rep}")
print(f"  File: {out_clean}")
print(f"{'='*50}")
