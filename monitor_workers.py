"""Monitor worker progress and detect rate limiting."""
import redis, json, time, requests
from datetime import datetime

rc = redis.Redis(host="localhost", port=6379, decode_responses=True)

done      = rc.hlen("pharma:done")
remaining = rc.llen("pharma:jobs")
results   = rc.hlen("pharma:results")
with_email = sum(1 for v in rc.hvals("pharma:results") if json.loads(v).get("email_count", 0) > 0)

# Test SearXNG response time + result count (rate limit indicator)
t0 = time.time()
try:
    r = requests.get("http://localhost:8888/search",
        params={"q": "pharma vietnam import email", "format": "json", "categories": "general"},
        timeout=10)
    elapsed = time.time() - t0
    result_count = len(r.json().get("results", []))
    status = f"OK — {result_count} results in {elapsed:.1f}s"
    if result_count < 5:
        status += " ⚠️  LOW RESULTS — possible rate limit"
    elif elapsed > 8:
        status += " ⚠️  SLOW — possible throttling"
except Exception as e:
    status = f"ERROR — {e}"

print(f"[{datetime.now().strftime('%H:%M:%S')}] SearXNG: {status}")
print(f"  Processed:    {done}/648")
print(f"  Queue left:   {remaining}")
print(f"  With email:   {with_email}")
print(f"  Hit rate:     {with_email/max(done,1)*100:.1f}%")
