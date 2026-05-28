"""
Build MASTER CSV combining:
  1. TradeImex (10 companies, customs data)
  2. VNPCA members filtered to importers/distributors (~141)
  3. DAV confirmed importers (VN- drug registrations, ~642)

Run: python build_master_csv.py
Output: output/vietnam_pharma_importers_MASTER_YYYYMMDD_HHMM.csv
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

IMPORT_DIST_KEYWORDS = [
    "import", "distribut", "wholesal", "trading", "supply chain",
    "logistics", "customs broker", "indent", "agent",
    "nhập khẩu", "phân phối", "bán buôn", "thương mại",
]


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
              'cong ty','cong ty co phan','ctcp','corporation','corp','ltd','inc','pte','pvt',
              'pharma','pharmaceutical','dược phẩm','duoc pham']:
        n = n.replace(s, '')
    return re.sub(r'[^a-z0-9]', '', n).strip()


def load_tradeimex() -> list[dict]:
    path = sorted(OUTPUT_DIR.glob("vietnam-drugs-importer_*.csv"))
    if not path:
        return []
    rows = []
    with open(path[-1], encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({
                "company_name":            r["company_name"].strip(),
                "company_name_vn":         "",
                "type":                    "Drug Importer (Customs Data)",
                "address":                 "",
                "phone":                   "",
                "email":                   "",
                "website":                 "",
                "representative":          "",
                "representative_position": "",
                "products":                r.get("product_name", "")[:200],
                "drug_count":              "",
                "sample_manufacturers":    "",
                "revenue_bn_vnd":          "",
                "staff":                   "",
                "source":                  "TradeImex customs data",
            })
    return rows


def load_vnpca() -> list[dict]:
    path = sorted(OUTPUT_DIR.glob("vnpca_companies_*.json"))
    if not path:
        return []
    data = json.loads(path[-1].read_text(encoding="utf-8"))
    rows = []
    for c in data:
        fields = [
            c.get("work_category_en", ""),
            c.get("capacity_manufacture_en", ""),
            c.get("product_en", ""),
            c.get("work_category", ""),
            c.get("capacity_manufacture", ""),
        ]
        text = " ".join(f.lower() for f in fields if f)
        if not any(kw in text for kw in IMPORT_DIST_KEYWORDS):
            continue

        wc = (c.get("work_category_en") or c.get("work_category") or "").lower()
        if "import" in wc and "distribut" in wc:
            ctype = "Importer & Distributor"
        elif "import" in wc:
            ctype = "Importer"
        else:
            ctype = "Distributor / Trader"

        url = c.get("user_url", "").strip()
        if url and not url.startswith("http"):
            url = "https://" + url

        rows.append({
            "company_name":            (c.get("display_name_en") or c.get("display_name") or "").strip(),
            "company_name_vn":         c.get("display_name", "").strip(),
            "type":                    ctype,
            "address":                 (c.get("address_en") or c.get("address") or "").strip(),
            "phone":                   c.get("phone", "").strip(),
            "email":                   c.get("user_email", "").strip(),
            "website":                 url,
            "representative":          c.get("representative", "").strip(),
            "representative_position": (c.get("representative_position_en") or c.get("representative_position") or "").strip(),
            "products":                (c.get("product_en") or c.get("product") or "")[:200].strip(),
            "drug_count":              "",
            "sample_manufacturers":    "",
            "revenue_bn_vnd":          c.get("revenue", "").strip(),
            "staff":                   c.get("staff_number", "").strip(),
            "source":                  "VNPCA member directory",
        })
    return rows


def load_dav_confirmed() -> list[dict]:
    path = sorted(OUTPUT_DIR.glob("dav_confirmed_importers_*.csv"))
    if not path:
        return []
    rows = []
    with open(path[-1], encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append({
                "company_name":            r["company_name"].strip(),
                "company_name_vn":         r["company_name"].strip(),
                "type":                    "Confirmed Drug Importer (VN- registry)",
                "address":                 r.get("address", "").strip(),
                "phone":                   "",
                "email":                   "",
                "website":                 "",
                "representative":          "",
                "representative_position": "",
                "products":                r.get("sample_drugs", "")[:200],
                "drug_count":              r.get("vn_drug_count", ""),
                "sample_manufacturers":    r.get("sample_manufacturers", ""),
                "revenue_bn_vnd":          "",
                "staff":                   "",
                "source":                  "DAV Vietnam Drug Registry (VN- filter)",
            })
    return rows


def deduplicate(rows: list[dict]) -> list[dict]:
    seen: dict[str, int] = {}
    out = []
    for r in rows:
        key = normalize(r["company_name"])[:40]
        if not key:
            out.append(r)
            continue
        if key not in seen:
            seen[key] = len(out)
            out.append(r)
        else:
            # Prefer the row with more data (phone/email filled in)
            existing = out[seen[key]]
            if not existing.get("phone") and r.get("phone"):
                existing["phone"] = r["phone"]
            if not existing.get("email") and r.get("email"):
                existing["email"] = r["email"]
            if not existing.get("website") and r.get("website"):
                existing["website"] = r["website"]
    return out


def main() -> None:
    tradeimex = load_tradeimex()
    vnpca     = load_vnpca()
    dav       = load_dav_confirmed()

    print(f"TradeImex:              {len(tradeimex)} companies")
    print(f"VNPCA (filtered):       {len(vnpca)} companies")
    print(f"DAV confirmed importers:{len(dav)} companies")

    # VNPCA has best data (phone, email, representative) — keep it first so dedup preserves it
    combined = deduplicate(vnpca + tradeimex + dav)
    print(f"After dedup:            {len(combined)} unique companies")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_path  = OUTPUT_DIR / f"vietnam_pharma_importers_MASTER_{timestamp}.csv"

    fieldnames = [
        "company_name", "company_name_vn", "type",
        "address", "phone", "email", "website",
        "representative", "representative_position",
        "products", "drug_count", "sample_manufacturers",
        "revenue_bn_vnd", "staff", "source",
    ]

    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(combined)

    print(f"\nSaved: {out_path}")

    counts = Counter(r["source"] for r in combined)
    for src, n in counts.most_common():
        print(f"  {n:4d}  {src}")


if __name__ == "__main__":
    main()
