"""
Read full raw DAV drug JSON, build complete drug list per company,
then add to the clean final CSV.
"""
import csv, json, sys
from collections import defaultdict
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

print("Loading raw drug data (214MB)...")
raw_path = sorted(OUTPUT_DIR.glob("dav_drugs_raw_*.json"))[-1]
drugs = json.loads(raw_path.read_text(encoding="utf-8"))
print(f"  {len(drugs)} records loaded")

# Build: company_name -> set of drug names
company_drugs = defaultdict(set)
company_manufacturers = defaultdict(set)

for drug in drugs:
    co   = drug.get("congTyDangKy") or {}
    name = (co.get("tenCongTyDangKy") or "").strip()
    reg  = (drug.get("soDangKy") or "").strip()
    if not name:
        continue
    # Only VN- drugs (confirmed imports)
    if not reg.startswith("VN-"):
        continue

    drug_name = (drug.get("tenThuoc") or "").strip()
    if drug_name:
        company_drugs[name].add(drug_name)

    mfr_co = drug.get("congTySanXuat") or {}
    mfr    = (mfr_co.get("tenCongTySanXuat") or "").strip()
    if mfr:
        company_manufacturers[name].add(mfr)

print(f"  Companies with VN- drugs: {len(company_drugs)}")

# Load clean final CSV
final_path = OUTPUT_DIR / "vietnam_pharma_CLEAN_FINAL_20260527.csv"
rows = list(csv.DictReader(open(final_path, encoding="utf-8-sig")))
print(f"  Companies in final CSV: {len(rows)}")

# Normalize helper for fuzzy match
import re
def norm(s):
    s = s.lower()
    for a, b in [('à','a'),('á','a'),('ả','a'),('ã','a'),('ạ','a'),('ă','a'),('ắ','a'),
                 ('ặ','a'),('ầ','a'),('ấ','a'),('ổ','o'),('ộ','o'),('ồ','o'),('ố','o'),
                 ('ợ','o'),('ơ','o'),('ờ','o'),('ớ','o'),('ọ','o'),('õ','o'),('ô','o'),
                 ('ề','e'),('ế','e'),('ệ','e'),('ể','e'),('ễ','e'),('è','e'),('é','e'),
                 ('ẹ','e'),('ê','e'),('ì','i'),('í','i'),('ị','i'),('ỉ','i'),('ĩ','i'),
                 ('ù','u'),('ú','u'),('ụ','u'),('ủ','u'),('ũ','u'),('ư','u'),('ừ','u'),
                 ('ứ','u'),('ự','u'),('ử','u'),('ữ','u'),('ỳ','y'),('ý','y'),('ỵ','y'),
                 ('ỷ','y'),('ỹ','y'),('đ','d')]:
        s = s.replace(a, b)
    return re.sub(r'[^a-z0-9]', '', s)

# Build normalized lookup for DAV drug data
norm_drug_map = {norm(k): (k, v) for k, v in company_drugs.items()}
norm_mfr_map  = {norm(k): v for k, v in company_manufacturers.items()}

matched = 0
fieldnames = list(rows[0].keys())
# Add new columns if not present
for col in ["all_drugs", "all_manufacturers", "vn_drug_count"]:
    if col not in fieldnames:
        fieldnames.append(col)

out_rows = []
for r in rows:
    name    = r["company_name"].strip()
    name_vn = r.get("company_name_vn", "").strip()
    key     = norm(name)
    key_vn  = norm(name_vn) if name_vn else ""

    # Try exact match first, then normalized
    drug_list = company_drugs.get(name) or company_drugs.get(name_vn)
    mfr_list  = company_manufacturers.get(name) or company_manufacturers.get(name_vn)

    if not drug_list:
        # Try normalized match
        hit = norm_drug_map.get(key) or (norm_drug_map.get(key_vn) if key_vn else None)
        if hit:
            drug_list = hit[1]
            mfr_list  = norm_mfr_map.get(key) or norm_mfr_map.get(key_vn, set())

    if drug_list:
        matched += 1

    r["all_drugs"]         = " | ".join(sorted(drug_list))        if drug_list else r.get("products", "")
    r["all_manufacturers"] = " | ".join(sorted(mfr_list)[:20])    if mfr_list  else r.get("sample_manufacturers", "")
    r["vn_drug_count"]     = str(len(drug_list)) if drug_list else r.get("drug_count", "")
    out_rows.append(r)

print(f"  Matched drug data for: {matched}/{len(rows)} companies")

# Save
out_path = OUTPUT_DIR / "vietnam_pharma_CLEAN_FINAL_v2_20260527.csv"
with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(out_rows)

print(f"\nUpdated: {out_path}")

# Show sample
print("\nSample drug lists:")
sample = [(r["company_name"], r["all_drugs"], r["vn_drug_count"])
          for r in out_rows if r.get("all_drugs")][:5]
for name, drugs_str, count in sample:
    sys.stdout.buffer.write(
        f"  {name[:45]} ({count} drugs): {drugs_str[:80]}...\n".encode("utf-8")
    )
