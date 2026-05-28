"""
Test DuckDuckGo search for personal emails on 10 sample companies.
Uses DDG HTML endpoint (no API key needed).
"""
import requests, re, time, sys
from urllib.parse import quote_plus

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", re.I)

GENERIC = {
    "info","contact","admin","support","hello","mail","office","sales","marketing",
    "hr","noreply","no-reply","webmaster","reception","feedback","lienhe","hotro",
    "cskh","web","infor","postmaster","help","general","billing","enquiry",
}

def is_personal(email: str) -> bool:
    prefix = email.split("@")[0].lower()
    domain = email.split("@")[-1].lower()
    if prefix in GENERIC:
        return False
    if not re.search(r"\.(com|net|org|vn|io|co|gov|edu|biz)(\.[a-z]{2})?$", domain):
        return False
    if "." not in prefix and len(prefix) > 12:
        return False
    return True

def ddg_search(query: str) -> list[str]:
    """Search DDG HTML and extract emails from snippets."""
    try:
        r = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers=HEADERS,
            timeout=10,
        )
        if r.status_code != 200:
            return []
        emails = {e.lower() for e in EMAIL_RE.findall(r.text) if is_personal(e)}
        return list(emails)
    except Exception as e:
        return []

COMPANIES = [
    ("Imexpharm Corporation",              "imexpharm.com"),
    ("DHG Pharma",                          "dhgpharma.com.vn"),
    ("Traphaco",                            "traphaco.com.vn"),
    ("DOMESCO",                             "domesco.com"),
    ("Công ty TNHH Dược phẩm DOHA",        ""),
    ("Công ty Cổ phần Dược phẩm Duy Tân",  ""),
    ("Công ty TNHH Bình Việt Đức",         ""),
    ("VIMEDIMEX",                           ""),
    ("OPC Pharmaceutical",                  "opcpharma.com"),
    ("Rohto-Mentholatum Vietnam",           "rohto.com.vn"),
]

def queries_for(name, domain):
    q = []
    short = re.sub(r'\b(joint stock company|jsc|co\.,? ?ltd|tnhh|corporation|limited)\b', '', name, flags=re.I).strip(" .,")
    q.append(f'"{short}" import manager OR procurement OR "general director" email Vietnam')
    q.append(f'"{short}" "@" contact pharma Vietnam')
    if domain:
        q.append(f'site:{domain} email')
        q.append(f'"@{domain}" import director')
    return q

print(f"{'Company':<42} {'Emails found'}")
print("-" * 90)

total_found = 0
for name, domain in COMPANIES:
    found = set()
    for q in queries_for(name, domain):
        emails = ddg_search(q)
        found.update(emails)
        time.sleep(1.5)  # polite delay

    found.discard("")
    total_found += len(found)

    line = f"{name[:41]:<42} {', '.join(sorted(found)) if found else '—'}"
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))

print(f"\nTotal personal emails found: {total_found} across {len(COMPANIES)} companies")
