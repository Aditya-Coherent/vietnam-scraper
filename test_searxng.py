import requests, json

r = requests.get(
    "http://localhost:8888/search",
    params={"q": "DHG Pharma Vietnam import manager email", "format": "json", "categories": "general"},
    timeout=15
)
print(f"Status: {r.status_code}")
d = r.json()
print(f"Results: {len(d.get('results', []))}")
for x in d.get("results", [])[:5]:
    print(f"  {x.get('url','')[:80]} | {x.get('title','')[:50]}")

# Also check if redis is available
try:
    import redis
    rc = redis.Redis(host="localhost", port=6379, decode_responses=True)
    rc.ping()
    print("\nRedis: available on localhost:6379")
except Exception as e:
    print(f"\nRedis: not available — {e}")
