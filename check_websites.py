import csv, sys
from pathlib import Path
rows = list(csv.DictReader(open('output/vietnam_pharma_importers_MASTER_20260526_1759.csv', encoding='utf-8-sig')))
with_site = [r for r in rows if r.get('website','').strip()]
for r in with_site[:20]:
    sys.stdout.buffer.write(f"{r['company_name'][:45]:<45} | {r['website']}\n".encode('utf-8'))
print(f'...total with website: {len(with_site)}')
