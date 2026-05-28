"""
Properly filter DAV drug registry data to confirmed importers only.

Logic:
  - VN-XXXXXXXX = foreign drug registered for import into Vietnam  -> IMPORTER
  - VD-XXXXXXXX = Vietnamese domestically manufactured drug        -> MANUFACTURER

A Vietnamese company is a confirmed importer if it has registered
at least one VN- drug. We use ALL registration records (not just samples)
so the classification is accurate.

Run AFTER dav_drugs_scraper.py (without --skip-raw):
    python filter_dav_importers.py

Output:
    output/dav_confirmed_importers_YYYYMMDD_HHMM.csv
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"


def find_latest_raw() -> Path:
    files = sorted(OUTPUT_DIR.glob("dav_drugs_raw_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit("No dav_drugs_raw_*.json found. Run dav_drugs_scraper.py first.")
    print(f"Using: {files[0]}")
    return files[0]


def normalize(name: str) -> str:
    n = name.lower()
    for a, b in [
        ('à','a'),('á','a'),('ả','a'),('ã','a'),('ạ','a'),('ă','a'),('ắ','a'),('ặ','a'),
        ('ầ','a'),('ấ','a'),('ổ','o'),('ộ','o'),('ồ','o'),('ố','o'),('ợ','o'),('ơ','o'),
        ('ò','o'),('ó','o'),('ọ','o'),('õ','o'),('ô','o'),('ề','e'),('ế','e'),('ệ','e'),
        ('ể','e'),('ễ','e'),('è','e'),('é','e'),('ẹ','e'),('ẽ','e'),('ê','e'),('ì','i'),
        ('í','i'),('ị','i'),('ỉ','i'),('ĩ','i'),('ù','u'),('ú','u'),('ụ','u'),('ủ','u'),
        ('ũ','u'),('ư','u'),('ừ','u'),('ứ','u'),('ự','u'),('ử','u'),('ữ','u'),('ỳ','y'),
        ('ý','y'),('ỵ','y'),('ỷ','y'),('ỹ','y'),('đ','d'),
    ]:
        n = n.replace(a, b)
    for s in ['joint stock company','jsc','co., ltd','co.,ltd','tnhh','cong ty co phan',
              'cong ty','công ty cổ phần','công ty tnhh','công ty','ctcp','corporation',
              'corp','ltd','inc','pte','pvt']:
        n = n.replace(s, '')
    return re.sub(r'[^a-z0-9]', '', n).strip()


def main() -> None:
    raw_path = find_latest_raw()
    print("Loading raw drug records...")
    drugs = json.loads(raw_path.read_text(encoding='utf-8'))
    print(f"  {len(drugs)} records loaded")

    # Per-company accumulators
    vn_count   = defaultdict(int)   # VN- registrations (foreign drugs)
    vd_count   = defaultdict(int)   # VD- registrations (domestic drugs)
    total_count = defaultdict(int)
    info        = {}                 # company metadata
    drug_names  = defaultdict(list)  # sample drug names
    mfr_names   = defaultdict(set)   # manufacturer names

    for drug in drugs:
        co    = drug.get('congTyDangKy') or {}
        name  = (co.get('tenCongTyDangKy') or '').strip()
        country = (co.get('nuocDangKy') or '').strip().lower()

        # Only Vietnamese registering companies
        if not name:
            continue
        if country and country not in ('viet nam', 'việt nam', 'vietnam'):
            continue

        reg = (drug.get('soDangKy') or '').strip()
        total_count[name] += 1

        if reg.startswith('VN-'):
            vn_count[name] += 1
        elif reg.startswith('VD-'):
            vd_count[name] += 1

        if name not in info:
            info[name] = {
                'address': (co.get('diaChiDangKy') or '').strip(),
                'country': (co.get('nuocDangKy') or '').strip(),
            }

        drug_name = (drug.get('tenThuoc') or '').strip()
        if drug_name and len(drug_names[name]) < 5:
            drug_names[name].append(drug_name)

        mfr_co = drug.get('congTySanXuat') or {}
        mfr = (mfr_co.get('tenCongTySanXuat') or '').strip()
        if mfr and len(mfr_names[name]) < 5:
            mfr_names[name].add(mfr)

    # Confirmed importers = at least 1 VN- registration
    confirmed = {name for name in vn_count if vn_count[name] >= 1}
    print(f"\nResults:")
    print(f"  Total Vietnamese registering companies: {len(total_count)}")
    print(f"  Confirmed importers (>=1 VN- drug):    {len(confirmed)}")
    print(f"  Pure manufacturers (only VD- drugs):   {len([n for n in vd_count if n not in confirmed])}")

    # Build output rows sorted by VN drug count descending
    rows = []
    for name in sorted(confirmed, key=lambda n: -vn_count[n]):
        rows.append({
            'company_name':          name,
            'address':               info[name]['address'],
            'vn_drug_count':         vn_count[name],
            'total_drug_count':      total_count[name],
            'vd_drug_count':         vd_count[name],
            'type':                  'Confirmed Importer (VN- registered drugs)',
            'sample_drugs':          ' | '.join(drug_names[name]),
            'sample_manufacturers':  ' | '.join(list(mfr_names[name])[:3]),
            'source':                'DAV Vietnam Drug Registry (VN- filter)',
        })

    # Save
    timestamp = datetime.now().strftime('%Y%m%d_%H%M')
    csv_path  = OUTPUT_DIR / f"dav_confirmed_importers_{timestamp}.csv"
    json_path = OUTPUT_DIR / f"dav_confirmed_importers_{timestamp}.json"

    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    json_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"\nSaved {len(rows)} confirmed importers:")
    print(f"  CSV:  {csv_path}")
    print(f"  JSON: {json_path}")
    print(f"\nTop 15 by VN-drug count:")
    for r in rows[:15]:
        sys.stdout.buffer.write(
            f"  {r['vn_drug_count']:4d} VN-drugs ({r['total_drug_count']:4d} total) — {r['company_name'][:55]}\n"
            .encode('utf-8')
        )

    return csv_path, rows


if __name__ == '__main__':
    main()
