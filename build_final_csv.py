"""
Build final CSV combining:
 - 10 confirmed importers from TradeImex (customs data)
 - VNPCA members whose description confirms importer/distributor activity

Run: python build_final_csv.py
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path

OUTPUT_DIR = Path(__file__).parent / "output"

TRADEIMEX_CSV = OUTPUT_DIR / "vietnam-drugs-importer_20260526_1459.csv"
VNPCA_JSON    = OUTPUT_DIR / "vnpca_companies_20260526_1535.json"

# Keywords in English fields that confirm import/distribution activity
IMPORT_DIST_KEYWORDS = [
    "import", "distribut", "wholesal", "trading", "supply chain",
    "logistics", "customs broker", "indent", "agent",
    # Vietnamese keywords
    "nhập khẩu", "phân phối", "bán buôn", "thương mại",
]

# Keywords that indicate pure manufacturer with NO import/dist role
EXCLUDE_ONLY_KEYWORDS = [
    "manufacturing only", "only manufactur",
]


def is_importer_or_distributor(company: dict) -> bool:
    """Return True if the VNPCA record clearly indicates import or distribution."""
    fields = [
        company.get("work_category_en", ""),
        company.get("capacity_manufacture_en", ""),
        company.get("product_en", ""),
        company.get("work_category", ""),
        company.get("capacity_manufacture", ""),
    ]
    text = " ".join(f.lower() for f in fields if f)

    return any(kw in text for kw in IMPORT_DIST_KEYWORDS)


def clean_website(url: str) -> str:
    if not url:
        return ""
    url = url.strip()
    if url and not url.startswith("http"):
        url = "https://" + url
    return url


def load_tradeimex() -> list[dict]:
    rows = []
    with open(TRADEIMEX_CSV, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append({
                "company_name":   r["company_name"].strip(),
                "company_name_vn": "",
                "type":           "Drug Importer (Customs Data)",
                "address":        "",
                "phone":          "",
                "email":          "",
                "website":        "",
                "representative": "",
                "representative_position": "",
                "products":       r.get("product_name", "")[:200],
                "revenue_bn_vnd": "",
                "staff":          "",
                "source":         "TradeImex customs data",
                "tradeimex_url":  r.get("company_url", ""),
            })
    return rows


def load_vnpca_importers() -> list[dict]:
    data = json.loads(VNPCA_JSON.read_text(encoding="utf-8"))
    rows = []
    for c in data:
        if not is_importer_or_distributor(c):
            continue

        # Determine type label
        wc = (c.get("work_category_en") or c.get("work_category") or "").lower()
        if "import" in wc and "distribut" in wc:
            ctype = "Importer & Distributor"
        elif "import" in wc:
            ctype = "Importer"
        else:
            ctype = "Distributor / Trader"

        rows.append({
            "company_name":   (c.get("display_name_en") or c.get("display_name") or "").strip(),
            "company_name_vn": c.get("display_name", "").strip(),
            "type":           ctype,
            "address":        (c.get("address_en") or c.get("address") or "").strip(),
            "phone":          c.get("phone", "").strip(),
            "email":          c.get("user_email", "").strip(),
            "website":        clean_website(c.get("user_url", "")),
            "representative": c.get("representative", "").strip(),
            "representative_position": (c.get("representative_position_en") or c.get("representative_position") or "").strip(),
            "products":       (c.get("product_en") or c.get("product") or "")[:200].strip(),
            "revenue_bn_vnd": c.get("revenue", "").strip(),
            "staff":          c.get("staff_number", "").strip(),
            "source":         "VNPCA member directory",
            "tradeimex_url":  "",
        })
    return rows


def deduplicate(rows: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for r in rows:
        key = re.sub(r"[^a-z0-9]", "", r["company_name"].lower())[:40]
        if key and key not in seen:
            seen.add(key)
            out.append(r)
    return out


def main() -> None:
    tradeimex = load_tradeimex()
    vnpca     = load_vnpca_importers()

    print(f"TradeImex:  {len(tradeimex)} companies")
    print(f"VNPCA filtered (importers/distributors): {len(vnpca)} companies")

    combined = deduplicate(tradeimex + vnpca)
    print(f"After dedup: {len(combined)} unique companies")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    out_path = OUTPUT_DIR / f"vietnam_pharma_importers_final_{timestamp}.csv"

    fieldnames = [
        "company_name", "company_name_vn", "type",
        "address", "phone", "email", "website",
        "representative", "representative_position",
        "products", "revenue_bn_vnd", "staff",
        "source", "tradeimex_url",
    ]

    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(combined)

    print(f"\nSaved: {out_path}")

    # Print breakdown by type
    from collections import Counter
    counts = Counter(r["type"] for r in combined)
    for t, n in counts.most_common():
        print(f"  {t}: {n}")


if __name__ == "__main__":
    main()
