# Pharma Scraper — Vietnam & Indonesia

Finds **API / drug importers and distributors** in Vietnam and Indonesia.

## Output

Each run produces two files per country in `output/`:
- `pharma_vietnam_YYYYMMDD_HHMM.csv`
- `pharma_vietnam_YYYYMMDD_HHMM.json`

**Fields collected per company:**
- Company name, website, city, country
- Business type (importer / distributor / wholesaler)
- Specialization (API, finished drugs, OTC, vaccines, etc.)
- Products imported (drug categories)
- Regulatory status (BPOM / DAV licensing notes)
- Up to 10 decision-maker contacts with name, title, email, LinkedIn

## Setup

```bash
cd pharma-scraper
pip install -r requirements.txt
cp .env.example .env
# Edit .env — fill in OPENAI_API_KEY and TAVILY_API_KEY at minimum
```

## Run

```bash
# Both countries (default)
python main.py

# Single country
python main.py --country Vietnam
python main.py --country Indonesia

# Fast mode (no website scraping, no contacts — just company names + profiles)
python main.py --skip-website --no-contacts

# Limit companies per country (good for testing)
python main.py --limit 20

# Combined
python main.py --country Vietnam --limit 30 --no-contacts
```

## How It Works

### Pipeline (per country)

```
1. Discovery
   ├── Tavily search (5 segments × 7 query templates)
   ├── DuckDuckGo search (free fallback)
   ├── B2B directory scraping (Kompass, TradeIndia, Panjiva, etc.)
   └── Regulatory DB (DAV Vietnam / BPOM Indonesia)
       → LLM name extraction + heuristic regex
       → Deduplicate → company name list

2. Website enrichment (per company)
   ├── DDG search → find official website URL
   ├── Fetch homepage (requests → scrapling fallback for Cloudflare)
   └── GPT-4o-mini → extract structured profile

3. Contact finding (per company)
   ├── Hunter.io domain-search (primary)
   ├── Apollo free people search (fallback)
   └── Hunter email-finder (fill gaps)

4. Export → CSV + JSON
```

### Discovery Sources

| Source | Type | Country coverage |
|--------|------|-----------------|
| Tavily search | Paid API | Any |
| DuckDuckGo | Free | Any |
| Kompass directory | Scrape | Both |
| TradeIndia / Tradeford | Scrape | Both |
| Panjiva / ImportGenius | Scrape | Both |
| DAV (Vietnam drug authority) | Scrape | Vietnam |
| BPOM (Indonesia FDA) | Scrape | Indonesia |

### Contact Sources

| Source | Priority | Notes |
|--------|----------|-------|
| Hunter.io domain-search | 1st | Verified emails, best for SE Asia |
| Apollo free people search | 2nd | Seniority-filtered (C-suite, VP, Director, Manager) |
| Hunter email-finder | Fill gaps | For named contacts without emails |

## API Keys

| Key | Required for | Where to get |
|-----|-------------|-------------|
| `OPENAI_API_KEY` | LLM name extraction + profile enrichment | platform.openai.com |
| `TAVILY_API_KEY` | Company discovery searches | app.tavily.com |
| `HUNTER_API_KEY` | Contact emails (primary) | hunter.io |
| `APOLLO_API_KEY` | Contact fallback | apollo.io |

**Minimum viable**: `OPENAI_API_KEY` + `TAVILY_API_KEY` — runs discovery and profile enrichment. Contact finding is skipped without Hunter/Apollo keys.

## Cache

Results are cached in `.cache/` to avoid redundant API calls:
- Discovery queries: 72 hours
- Contact lookups: 24 hours
- LLM extractions: 7 days

Delete `.cache/` to force a fresh run.
