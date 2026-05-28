"""
Audit the master list to identify clean vs corrupted/wrong entries.
Keep only:
  1. VNPCA member directory companies
  2. DAV companies with clean (non-corrupted) Vietnamese names
Remove:
  - Companies with garbled encoding in names (replacement chars)
  - Non-pharma entries (hospitals, wrong country matches)
  - TradeImex (customs data, low confidence)
"""
import csv, re, sys
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

master = list(csv.DictReader(open(
    sorted(OUTPUT_DIR.glob("vietnam_pharma_importers_MASTER_*.csv"))[-1],
    encoding="utf-8-sig"
)))

GARBLED_RE = re.compile(r'[^\x00-\x7FÀ-ɏḀ-ỿ̀-ͯ]')

# Non-pharma keywords that shouldn't be in an importer list
NON_PHARMA = [
    "hospital", "clinic", "bệnh viện", "benh vien", "university", "institute",
    "school", "college", "research center", "trường", "truong", "viện nghiên",
    "oncology", "lung central", "cancer",
]

def is_garbled(name: str) -> bool:
    # Contains replacement chars or high density of non-latin/non-vietnamese chars
    if '�' in name or '?' in name:
        return True
    # Check for mojibake patterns: sequences of chars that don't belong together
    weird = re.findall(r'[^\x00-\x7FÀ-ɏẠ-ỹA-z -/0-9]', name)
    if len(weird) > 3:
        return True
    return False

def is_non_pharma(name: str) -> bool:
    n = name.lower()
    return any(kw in n for kw in NON_PHARMA)

keeps = []
removed_garbled = []
removed_non_pharma = []
removed_tradeimex = []

for r in master:
    name = r["company_name"].strip()
    source = r.get("source", "")

    # Drop TradeImex
    if "TradeImex" in source:
        removed_tradeimex.append(name)
        continue

    # Drop non-pharma
    if is_non_pharma(name):
        removed_non_pharma.append(name)
        continue

    # For DAV companies, check name encoding
    if "DAV" in source and is_garbled(name):
        removed_garbled.append(name)
        continue

    keeps.append(r)

print(f"Original total:       {len(master)}")
print(f"Removed TradeImex:    {len(removed_tradeimex)}")
print(f"Removed non-pharma:   {len(removed_non_pharma)}")
print(f"Removed garbled DAV:  {len(removed_garbled)}")
print(f"Clean remaining:      {len(keeps)}")
print(f"\nBy source:")
from collections import Counter
c = Counter(r["source"] for r in keeps)
for src, n in c.most_common():
    sys.stdout.buffer.write(f"  {n:4d}  {src}\n".encode("utf-8"))

print(f"\nSample removed (garbled):")
for n in removed_garbled[:10]:
    sys.stdout.buffer.write(f"  {n}\n".encode("utf-8"))

print(f"\nSample removed (non-pharma):")
for n in removed_non_pharma:
    sys.stdout.buffer.write(f"  {n}\n".encode("utf-8"))
