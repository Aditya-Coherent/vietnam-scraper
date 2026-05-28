import csv, re, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"
master = list(csv.DictReader(open(
    sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1],
    encoding="utf-8-sig"
)))

dav = [r for r in master if "DAV" in r.get("source","")]

# A clean Vietnamese/English pharma company name should:
# - Start with "Công ty" or "CONG TY" or an English word
# - Contain recognizable pharma words
# - NOT be a hospital, foreign branch office of a non-Vietnam entity

FOREIGN_INDICATORS = [
    # Foreign manufacturers who registered drugs but aren't Vietnam importers
    "ltd.", "co., ltd", "pvt", "pte.", "s.a.", "gmbh", "s.r.o", "a/s",
    "inc.", "corp.", "plc", "llc", "b.v.", "n.v.", "ag ", " kg ",
    "pharmaceutical co", "pharma co.,", "laboratories ltd",
    # Countries suggesting foreign entity
    "india", "korea", "japan", "china", "germany", "france", "usa", "uk",
    "thailand", "singapore", "taiwan", "indonesia", "malaysia", "pakistan",
    "hungary", "poland", "czech", "slovak", "swiss", "swiss", "australia",
    "belgium", "netherlands", "denmark", "sweden", "spain", "italy",
    "phils", "philippines",
]

HOSPITAL_KEYWORDS = [
    "hospital", "bệnh viện", "clinic", "benh vien", "trung tâm y tế",
    "trung tam y te", "oncology", "cancer", "lung central",
]

NON_PHARMA = [
    "rubber", "plastic", "textile", "garment", "food", "beverage",
    "construction", "real estate", "steel", "cement", "oil", "gas",
    "logistics only", "university", "school", "college",
]

clean = []
removed_foreign = []
removed_hospital = []
removed_non_pharma = []

for r in dav:
    name = r["company_name"].strip()
    name_lower = name.lower()

    if any(kw in name_lower for kw in HOSPITAL_KEYWORDS):
        removed_hospital.append(name)
        continue

    if any(kw in name_lower for kw in NON_PHARMA):
        removed_non_pharma.append(name)
        continue

    # Foreign company: has foreign suffix AND no "Việt Nam" or "Vietnam" in name
    is_foreign_suffix = any(kw in name_lower for kw in FOREIGN_INDICATORS)
    has_vn = "việt nam" in name_lower or "vietnam" in name_lower or "viet nam" in name_lower
    is_vn_company = name_lower.startswith("công ty") or name_lower.startswith("cong ty") or name_lower.startswith("chi nhánh")

    if is_foreign_suffix and not has_vn and not is_vn_company:
        removed_foreign.append(name)
        continue

    clean.append(r)

print(f"DAV total:            {len(dav)}")
print(f"Removed hospitals:    {len(removed_hospital)}")
print(f"Removed non-pharma:   {len(removed_non_pharma)}")
print(f"Removed foreign mfrs: {len(removed_foreign)}")
print(f"Clean DAV remaining:  {len(clean)}")

print(f"\nSample removed (foreign manufacturers):")
for n in removed_foreign[:20]:
    sys.stdout.buffer.write(f"  {n}\n".encode("utf-8"))

print(f"\nSample removed (hospitals):")
for n in removed_hospital:
    sys.stdout.buffer.write(f"  {n}\n".encode("utf-8"))

print(f"\nSample removed (non-pharma):")
for n in removed_non_pharma:
    sys.stdout.buffer.write(f"  {n}\n".encode("utf-8"))
