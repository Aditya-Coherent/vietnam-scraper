"""
Build the ultimate combined CSV with all contact data gathered so far.
Merges: master list + Apollo contacts + website contacts + directory contacts
"""
import csv, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

# Load master
master = {r["company_name"].strip(): r for r in csv.DictReader(
    open(sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1], encoding="utf-8-sig")
)}

# Load Apollo + website personal contacts (email-level)
personal = {}  # company_name -> list of contact dicts
for path in list(OUTPUT_DIR.glob("vnpca_revealed_contacts_*.csv")) + \
            list(OUTPUT_DIR.glob("all_revealed_contacts_*.csv")) + \
            list(OUTPUT_DIR.glob("website_contacts_*.csv")):
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        name = r.get("company_name","").strip()
        email = r.get("contact_email","").strip().lower()
        if not email:
            continue
        personal.setdefault(name, [])
        if not any(c["contact_email"] == email for c in personal[name]):
            personal[name].append(r)

# Load directory contacts (rep name + phone mostly)
dir_contacts = {}  # company_name -> dict
dir_path = sorted(OUTPUT_DIR.glob("directory_contacts_*.csv"))
if dir_path:
    for r in csv.DictReader(open(dir_path[-1], encoding="utf-8-sig")):
        name = r.get("company_name","").strip()
        dir_contacts[name] = r

# Build output rows
rows = []
for company_name, m in master.items():
    base = {
        "company_name":            company_name,
        "company_name_vn":         m.get("company_name_vn",""),
        "type":                    m.get("type",""),
        "address":                 m.get("address",""),
        "company_phone":           m.get("phone",""),
        "company_email":           m.get("email",""),
        "company_website":         m.get("website",""),
        "legal_representative":    m.get("representative",""),
        "representative_position": m.get("representative_position",""),
        "drug_count":              m.get("drug_count",""),
        "source":                  m.get("source",""),
    }

    # Enrich from directory (fills rep name + phone where VNPCA had nothing)
    d = dir_contacts.get(company_name, {})
    if d:
        if not base["legal_representative"] and d.get("representative"):
            base["legal_representative"] = d["representative"]
        if not base["company_phone"] and d.get("phone"):
            base["company_phone"] = d["phone"]
        if not base["company_email"] and d.get("email"):
            base["company_email"] = d["email"]
        if not base["address"] and d.get("address"):
            base["address"] = d["address"]

    # Add personal contacts (Apollo / website)
    contacts = personal.get(company_name, [])
    if contacts:
        for i, c in enumerate(contacts[:3]):  # max 3 personal contacts per company
            sfx = f"_{i+1}" if i > 0 else ""
            base[f"contact_name{sfx}"]    = c.get("contact_name","") or c.get("name","")
            base[f"contact_title{sfx}"]   = c.get("contact_title","") or c.get("title","")
            base[f"contact_email{sfx}"]   = c.get("contact_email","") or c.get("email","")
            base[f"contact_phone{sfx}"]   = c.get("contact_phone","") or c.get("phone","")
            base[f"contact_linkedin{sfx}"]= c.get("contact_linkedin","") or c.get("linkedin_url","")
    else:
        base["contact_name"]     = ""
        base["contact_title"]    = ""
        base["contact_email"]    = ""
        base["contact_phone"]    = ""
        base["contact_linkedin"] = ""

    rows.append(base)

# Save
out_path = OUTPUT_DIR / "vietnam_pharma_ULTIMATE_20260527.csv"
fieldnames = [
    "company_name","company_name_vn","type","address",
    "company_phone","company_email","company_website",
    "legal_representative","representative_position",
    "drug_count","source",
    "contact_name","contact_title","contact_email","contact_phone","contact_linkedin",
    "contact_name_2","contact_title_2","contact_email_2","contact_phone_2","contact_linkedin_2",
    "contact_name_3","contact_title_3","contact_email_3","contact_phone_3","contact_linkedin_3",
]
with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)

# Stats
has_any_contact  = sum(1 for r in rows if r.get("contact_email") or r.get("company_email") or r.get("company_phone"))
has_personal     = sum(1 for r in rows if r.get("contact_email"))
has_company_info = sum(1 for r in rows if r.get("company_phone") or r.get("company_email"))
has_rep          = sum(1 for r in rows if r.get("legal_representative"))
no_anything      = sum(1 for r in rows if not r.get("contact_email") and not r.get("company_email") and not r.get("company_phone") and not r.get("legal_representative"))

print(f"Total companies:              {len(rows)}")
print(f"Have personal contact email:  {has_personal}")
print(f"Have company phone/email:     {has_company_info}")
print(f"Have legal rep name:          {has_rep}")
print(f"Have ANY contact info:        {has_any_contact}")
print(f"Completely empty:             {no_anything}")
print(f"\nSaved: {out_path}")
