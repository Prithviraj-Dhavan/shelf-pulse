# Netr Founding Engineer Take-Home — Peakfuel Intelligence Pipeline

Production-grade ad and visibility analytics pipeline for quick-commerce brands (Blinkit, Zepto, Instamart), built for **Peakfuel** on the **QuickShelf** platform.

---

## 1. How to Run Everything

This repository runs with standard Python 3.11+ using the provided `Makefile` (or `run.bat` / `run.sh`).

### Prerequisites
- Python 3.11+ (Python 3.12 recommended)
- QuickShelf mock server running locally (`python quickshelf_mock.py` on `http://127.0.0.1:8765`)

### Setup & Execution Commands

```bash
# 1. Setup virtual environment & dependencies
make setup
# Windows alternative: run.bat setup

# 2. Run the resumable, polite crawler (crawls all 14 days, newest day first)
make crawl
# Windows alternative: run.bat crawl

# 3. Run the SIGKILL & resume demonstration test
make crawl-resume-demo
# Windows alternative: run.bat crawl-resume-demo

# 4. Run the Data Quality & Trust Check suite
make checks
# Windows alternative: run.bat checks

# 5. Run the Golden Evaluation Suite (45 questions, 100% grounded)
make eval
# Windows alternative: run.bat eval

# 6. Run the full unit and integration test suite
make test
# Windows alternative: run.bat test

# 7. Start the Morning Dashboard & Grounded Ask-Box (opens http://127.0.0.1:8000)
make serve
# Windows alternative: run.bat serve

# Run full pipeline end-to-end in one shot:
make all
# Windows alternative: run.bat all
```

### Environment Variables (Optional LLM Configuration)
The Morning Page and Grounded Ask-Box work out of the box with zero external keys (using the built-in deterministic semantic engine). To connect a live LLM for conversational tool-calling:
```bash
export LLM_PROVIDER="gemini"            # Options: gemini | openai | anthropic
export LLM_API_KEY="your-api-key-here"
export LLM_MODEL="gemini-2.5-flash"     # Options: gemini-2.5-flash | gpt-4o-mini | claude-3-5-sonnet-20241022
```

---

## 2. Main Choices and Why

### 2.1 Storage: SQLite (WAL Mode)
- **Why SQLite here**: Zero operational overhead, single-file distribution, embedded transactional ACID guarantees. By enabling **Write-Ahead Logging (`PRAGMA journal_mode=WAL`)** and `PRAGMA synchronous=NORMAL`, read queries (dashboard/ask-box) never block write transactions (crawler/checks).
- **At-Scale Replacement**: SQLite is ideal for single-node analytical exploration (<100GB). At enterprise scale (millions of SERP listings/day), it is replaced by **ClickHouse** for sub-second columnar aggregations and **PostgreSQL** for task scheduling state.

### 2.2 Crawl Strategy: Day-Major, Newest Day First & Atomic Transactions
- **Day-Major, Newest Day First (`2026-11-14` down to `2026-11-01`)**: A brand manager's primary priority is today's visibility. If a crawl is interrupted halfway, the most recent, actionable days are already 100% complete.
- **Polite Global Rate Limiting**: An adaptive token bucket enforces $\le 8.5$ req/s globally across all worker threads. When an HTTP 429 occurs, a thread-safe `pause_until` event freezes all workers for `Retry-After` seconds + jitter, preventing cascade failures.
- **Silent Failure Detection**: HTTP 200 responses with empty results that omit the `"total"` field are detected as silent upstream failures and retried with backoff. Legitimate empty searches (`total: 0`, e.g. matcha in Pune) are marked `empty_confirmed` and completed without wasteful retries.
- **Atomic Per-Task Transactions**: Listings and task state are committed in a single SQLite transaction per search cell. A `kill -9` at any microsecond leaves only complete, untruncated tasks.

### 2.3 Metric Definitions: Ratio of Sums & Search Volume Weighting
- **First Screen**: Strictly positions 1 through 8.
- **Owned vs Rented Separation**: Organic and sponsored visibility are tracked separately. Collapsing them into a single metric obscures ad campaign drops.
- **Ratio of Sums with Search Volume Weighting**:
  $$\text{Aggregated Visibility} = \frac{\sum_{\text{cells}} (\text{Peakfuel slots in 1-8}) \times \text{monthly\_searches}_k}{\sum_{\text{cells}} 8 \times \text{monthly\_searches}_k}$$
  High-volume search terms like `protein bar` (92,000 monthly searches) carry proportionally higher commercial weight than niche terms like `matcha powder` (2,400).
- **Canonical Store De-duplication & Cell Count**:
  The platform exposes 12 raw dark-store identifiers (7 in Bengaluru, 5 in Pune). Our data quality engine dynamically discovers that store S07 ("Indiranagar 100ft Rd", Bengaluru) shares identical latitude and longitude coordinates (`12.9784, 77.6408`) and 100% identical SERP ranking fingerprints with store S03 ("Indiranagar", Bengaluru). S07 is therefore resolved as an alias of S03, yielding **11 distinct canonical physical dark stores** (6 in Bengaluru, 5 in Pune).
  Over the 14-day observation window across all 12 tracked keywords, the total monitored universe is:
  $$\text{Total Monitored Cells} = 14 \text{ days} \times 11 \text{ canonical dark stores} \times 12 \text{ keywords} = 1,848 \text{ cells}.$$
- **Strict Trust Isolation**: Missing or unmeasured cells are **never** shown as zero. They are excluded from both numerator and denominator, with coverage percentage reported alongside every metric.

### 2.4 Cause Attribution Hierarchy
When Peakfuel loses first-screen slots, the cause is attributed using a deterministic priority hierarchy based on quick-commerce operating realities:
1. **`OUT_OF_STOCK` (First Priority)**: Per `BACKGROUND.md`, always verify inventory before blaming algorithms or competition. If a Peakfuel product in positions 1–8 went out of stock, it is flagged first.
2. **`COMPETITOR_SPONSORED`**: A competitor boosted paid ad slots in positions 1–8.
3. **`COMPETITOR_ORGANIC`**: A competitor gained organic relevance rank.
4. **`OWN_AD_CHANGE`**: Peakfuel's own sponsored slots decreased or lapsed.
5. **`UNEXPLAINED`**: Algorithmic ranking reshuffle.

### 2.5 Ask-Box Architecture: Tool Calling Over Semantic Layer
- **No Free-Form SQL**: The LLM never writes raw SQL or sees unaggregated rows. It interacts strictly through predefined semantic tools (`get_verdict`, `get_visibility`, `get_lost_ground`, `get_stock_issues`, `get_competitor_shifts`, `get_data_quality`, `list_dimensions`).
- **Shared Implementation**: The ask-box tools call the exact same underlying `MetricsEngine` functions that power the dashboard.
- **Automated Numeric Grounding Verifier**: An automated verification layer extracts all numbers from the assistant's final response and asserts that each exists in the tool output JSON. If ungrounded numbers appear, the response fails verification.

---

## 3. What I Left Out on Purpose and Why

1. **No Free-Form Text-to-SQL for the Ask-Box**:
   *Why*: LLMs writing raw SQL against SQLite hallucinate column names, fail on complex ratio-of-sums formulas, ignore canonical store de-duplication rules, and create severe prompt-injection vulnerabilities. Enforcing tool calling over a fixed semantic layer guarantees 100% metric consistency with the dashboard.
2. **No Frontend JavaScript Frameworks or Build Steps**:
   *Why*: The morning dashboard is built with vanilla HTML5, CSS3, and native inline SVG charts. It requires zero Node.js runtime, zero `npm install` steps, has zero external CDN dependencies, and works completely offline in air-gapped environments.
3. **No Speculative Sales or Ad Spend Estimations**:
   *Why*: QuickShelf provides search rankings and stock status, not cart conversions or ad budgets. Fabricating revenue numbers damages user trust. The assistant explicitly declines out-of-scope spend and revenue queries.
4. **No Heavy Headless Browser for Crawling**:
   *Why*: Headless Chromium introduces high memory footprint (300MB+ per tab), flakiness, and 10x slower execution. Replicating direct HTTP API calls via `httpx` delivers sub-second speeds, zero DOM dependencies, and clean error handling.

---

## 4. Scaling Architecture: 40 Stores × 150 Keywords × 4 Runs/Day

### The Arithmetic
- **Searches per run**: 40 stores × 150 keywords = **6,000 searches per run**.
- **HTTP requests per run**: Up to 3 pages per search = up to **18,000 requests per run**.
- **Daily volume (4 runs/day)**: 18,000 requests × 4 = **72,000 requests/day** (24,000 searches/day).
- **Run window budget**: If each run must complete within 30 minutes (1,800 seconds), required global throughput is:
  $$\frac{18,000 \text{ requests}}{1,800 \text{ seconds}} = 10 \text{ requests/second}$$

### Architecture for Scale
```
[Distributed Cron / Airflow / Temporal]
       │
       ▼ (Dispatches 6,000 tasks per run)
[Redis / SQS Priority Task Queue] (Keyed by run_id:platform:store:keyword)
       │
 ┌─────┴────────────────────────┐
 │ Distributed Worker Pool      │ (Kubernetes / ECS Tasks)
 │ - Celery / Temporal Workers  │
 │ - Residential Proxy Pool     │ (BrightData / Oxylabs rotating per-city IPs)
 │ - Token-Bucket Rate Pacers   │ (Per-store budget: max 2 req/s per dark store)
 └─────┬────────────────────────┘
       │
 ┌─────┴───────────────────────────────────────────────────────┐
 │ Ingestion & Storage Pipeline                                │
 │ 1. Raw Compressed JSON -> S3 / GCS (gs://netr-raw-serps/...)│
 │ 2. Parsing & Normalization -> ClickHouse Kafka Engine        │
 │ 3. Analytical Storage -> ClickHouse Cluster                 │
 │    - Table: listings_local PARTITION BY toYYYYMM(day)       │
 │    - ORDER BY (store_id, keyword, day, position)            │
 └─────┬───────────────────────────────────────────────────────┘
       │
       ▼
 [Data Quality Gate (Great Expectations / Custom DQ Engine)]
 │ - Coverage >= 95% threshold check
 │ - Anomaly alerts via PagerDuty / Slack webhook
 └─────┬───────────────────────────────────────────────────────┘
       │
       ▼ (Promoted to Trusted Production Views)
 [Semantic Cache Layer (Redis)] -> Morning Dashboard & Grounded Ask-Box
```

1. **Queueing & Idempotent Task Keys**:
   Task key format: `crawl_run_id:platform:store_id:keyword:page`. Tasks are distributed via Redis or AWS SQS with dead-letter queues. Workers claim tasks using visibility timeouts.
2. **Per-Platform & Per-Store Rate Budgets**:
   Real quick-commerce platforms rate limit per IP and per dark store. Sharding worker pools by dark store with localized rate limiters ensures no single store exceeds 2 req/s.
3. **Partitioned Analytical Storage (ClickHouse)**:
   Listings are partitioned by month and sorted by `(platform, store_id, keyword, day, position)`. ClickHouse computes search-weighted visibility across 50 million rows in < 25ms.
4. **Object Storage for Raw Payloads**:
   Raw HTTP responses are compressed (zstandard) and written to object storage (`s3://netr-quickshelf-raw/{run_id}/{store}/{keyword}.zst`), decoupling raw audit archives from the analytical database.
5. **DQ Gates & Automated Alerting**:
   Before updating customer-facing dashboards, an automated DQ gate validates overall coverage ($\ge 95\%$), SERP position contiguity, and checks for sudden city-wide drops. If a drop exceeds threshold, an alert triggers and the prior trusted snapshot remains active.
6. **Semantic Caching**:
   Common dashboard queries (14-day trend, verdict line, top movers) are pre-materialized and cached in Redis with instant TTL invalidation upon crawl completion.

---

## 5. Where I Disagreed with the AI's Code

Documented verbatim in [`AI_LOG.md`](file:///d:/Netr%20Assignment/AI_LOG.md):

1. **WindowsApps Execution Alias**: AI initially attempted to run the Python virtual environment using the Windows Store Python alias, which failed in sandboxed execution due to restricted `WindowsApps` permissions. Corrected by provisioning standalone CPython 3.12 via `uv` into standard user space.
2. **Rate Limiting 429 Cascade**: AI initially implemented per-thread local sleeps on HTTP 429. Because QuickShelf's token bucket is server-wide, the remaining 7 threads continued hitting 429s in a thundering herd. Corrected by creating an adaptive global pause (`RateLimiter.pause`) that freezes all workers simultaneously.
3. **Silent Failure Detection**: AI initially treated any HTTP 200 with empty results as an empty search. Corrected to verify the presence of the `"total"` field, properly separating simulated soft-empty server bugs (missing `"total"`) from legitimate empty searches (`total: 0`).
4. **Upstream 502 Partial Retention**: AI initially considered failing the whole task when page 2 returned 502. Corrected to mark the task `partial` while preserving Page 1 first-screen listings in the database, ensuring zero visibility data is lost for positions 1–8.
5. **Duplicate Store Alias Mapping**: AI initially aggregated stores by raw store ID, giving the duplicated Indiranagar store twice the weight. Corrected by discovering identical coordinates and SERP fingerprints dynamically, establishing `canonical_store` resolution.
6. **Numeric Grounding Verifier Collection Bounds**: AI's initial verifier only inspected scalar leaf nodes in tool JSON, causing dimension count questions (e.g. "12 stores") to fail grounding checks. Corrected by explicitly including collection lengths and metadata counts.
7. **Local Proxy Loopback Interception**: AI initially created bare `httpx.Client()` instances without `trust_env=False`. When running inside sandboxed or enterprise environments with an `HTTP_PROXY` configured, local loopback requests to `127.0.0.1:8765` were routed through the proxy and rejected with HTTP 400. Corrected by setting `trust_env=False` across all local clients and adding `NO_PROXY=*`.
8. **Unicode Non-Breaking Hyphens in Date Parsing**: AI's initial numeric grounding verifier used standard ASCII `-` matching for date stripping. Modern LLMs frequently emit Unicode non-breaking hyphens (`\u2011`) in date ranges (e.g. `2026‑11‑13`), causing the date to be split into ungrounded year and day tokens. Corrected by normalizing Unicode hyphens and dashes prior to extraction.
9. **Offline Asset Bundling vs CDN**: AI initially linked external Tailwind CDN without local fallback, causing the dashboard layout to break in air-gapped or offline environments. Corrected by bundling `tailwind.min.js` locally in `/static` with automated fallback.

---

## 6. Part 1 — Zepto Live Crawl Summary

- **Deliverables Location**:
  - Results CSV: [`part1_zepto/output/zepto_results.csv`](file:///d:/Netr%20Assignment/part1_zepto/output/zepto_results.csv) (11 exact columns)
  - Crawler code: [`part1_zepto/crawler.py`](file:///d:/Netr%20Assignment/part1_zepto/crawler.py)
  - Technical Report: [`part1_zepto/NOTES.md`](file:///d:/Netr%20Assignment/part1_zepto/NOTES.md)
  - Raw JSON Samples: [`part1_zepto/raw/`](file:///d:/Netr%20Assignment/part1_zepto/raw/)
- **Target Brand**: *The Whole Truth*
- **Scope**: 3 Bengaluru localities (Koramangala 5th Block 560095, Whitefield 560066, Yelahanka New Town 560064) × 10 keywords = 30 searches.
