import redis, json
rc = redis.Redis(host="localhost", port=6379, decode_responses=True)
jobs = [rc.lindex("pharma:jobs", i) for i in range(3)]
for j in jobs:
    print(json.loads(j)["company_name"])
print(f"Total queued: {rc.llen('pharma:jobs')}")
