import csv, sys
from pathlib import Path
from collections import Counter

OUTPUT_DIR = Path(__file__).parent / "output"
rows = list(csv.DictReader(open(OUTPUT_DIR / "vietnam_pharma_CLEAN_FINAL_20260527.csv", encoding="utf-8-sig")))

counts = Counter(r["type"] for r in rows)
print(f"Total: {len(rows)}\n")
for t, n in counts.most_common():
    sys.stdout.buffer.write(f"  {n:4d}  {t}\n".encode("utf-8"))
