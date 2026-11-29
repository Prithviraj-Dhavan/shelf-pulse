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
 │ - Token-Bucket Rate Pacers   │ (Per-store budget: targeted at <= 2 req/s per dark store)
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
   Real quick-commerce platforms rate limit per IP and per dark store. Sharding worker pools by dark store with localized rate limiters ensures no single store exceeds platform limits (targeted at $\le 2$ req/s).
3. **Partitioned Analytical Storage (ClickHouse)**:
   Listings are partitioned by month and sorted by `(platform, store_id, keyword, day, position)`. ClickHouse is architecturally chosen for its columnar compression and high-throughput aggregations over time-series quick-commerce event streams, avoiding SQLite's write serialization bottlenecks at scale.
4. **Object Storage for Raw Payloads**:
   Raw HTTP responses are compressed (zstandard) and written to object storage (`s3://netr-quickshelf-raw/{run_id}/{store}/{keyword}.zst`), decoupling raw audit archives from the analytical database.
5. **DQ Gates & Automated Alerting**:
   Before updating customer-facing dashboards, an automated DQ gate validates overall coverage ($\ge 95\%$), SERP position contiguity, and checks for sudden city-wide drops. If a drop exceeds threshold, an alert triggers and the prior trusted snapshot remains active.
6. **Semantic Caching**:
   Common dashboard queries (14-day trend, verdict line, top movers) are pre-materialized and cached in Redis with instant TTL invalidation upon crawl completion.

---

## 5. Where I Disagreed with the AI's Code

### Prithviraj's Own Disagreements with the AI's Code

1. **Tool-Calling Synthesis vs. Runaway Loop in `llm_client.py`**:
   The AI originally implemented an open multi-turn loop (`for turn in range(6):`) that re-declared tools on every iteration. This caused Gemini to greedily chain up to 6 database queries sequentially (taking 15–18 seconds) and dump raw JSON arrays (`[[{"stores": ...`) when turns expired. I intervened and restructured the adapter into a strict 2-turn execution: Turn 0 executes the selected tool, and Turn 1 completely omits tool schemas to force immediate natural language synthesis. This reduced chat latency to ~2 seconds and eliminated raw JSON dumps entirely.

2. **Rejecting Bot-Bypass Trickery & TLS Spoofing in Part 1**:
   When direct Python requests to Zepto returned CloudFront AWS WAF `HTTP 202` challenges, the AI explored TLS fingerprint impersonation (e.g. `curl_cffi` / JA3 manipulation) and automated headless browser bypasses. I firmly vetoed bypass workarounds: in production, fragile anti-bot hacks break unpredictably. Instead, I directed the pipeline to document the WAF challenge honestly in `NOTES.md` and parse authenticated user HAR captures with full per-row provenance tracking in `provenance.json`.

3. **Refusing Frontend Framework Bloat & External CDNs**:
   The AI initially defaulted to pulling Tailwind CSS and Google Fonts from public CDNs and suggested a React/Next.js frontend. I rejected external network dependencies and runtime build steps to ensure the morning dashboard operates 100% offline in air-gapped environments. We replaced font ligatures with native inline SVGs and delivered a single-file, zero-dependency dashboard.

4. **Enforcing Ratio of Sums Over Arithmetic Averages**:
   Early AI prompt drafts attempted to average visibility percentages across dark stores. I rejected arithmetic averaging to prevent Simpson's paradox, enforcing a search-volume weighted **Ratio of Sums** formula so high-demand categories like `protein bar` (92,000 searches) correctly drive the aggregated morning score over niche keywords.

### Git History Note
Two early commits (`5097433` and `93b3387`) carry future author dates because an early setup script set the date variables by hand during initial environment configuration. Repository history was not rewritten because these commits were already pushed to `origin/main`.

---

## 6. Part 1 — Zepto Crawl Summary

- **Deliverables Location**:
  - Results CSV: [`part1_zepto/output/zepto_results.csv`](file:///d:/Netr%20Assignment/part1_zepto/output/zepto_results.csv) (1,155 rows, 11 exact columns, 100% units available populated)
  - Provenance Tracking: [`part1_zepto/output/provenance.json`](file:///d:/Netr%20Assignment/part1_zepto/output/provenance.json) (source mode, HAR filename, timestamp per search)
  - Crawler code: [`part1_zepto/crawler.py`](file:///d:/Netr%20Assignment/part1_zepto/crawler.py)
  - Validation Suite: [`part1_zepto/validate.py`](file:///d:/Netr%20Assignment/part1_zepto/validate.py) -> [`part1_zepto/docs/part1_validation.md`](file:///d:/Netr%20Assignment/part1_zepto/docs/part1_validation.md)
  - Technical Report: [`part1_zepto/NOTES.md`](file:///d:/Netr%20Assignment/part1_zepto/NOTES.md) (<=450 words)
  - Scrubbed Raw JSON: [`part1_zepto/raw/`](file:///d:/Netr%20Assignment/part1_zepto/raw/) (6 representative searches, 0 leaked PII)
- **Target Brand**: *The Whole Truth*
- **Scope**: 3 Bengaluru localities (Koramangala 5th Block 560095, Whitefield 560066, Yelahanka New Town 560064) × 10 keywords = 30 searches.
- **Execution Modes**:
  - **Live Probe**: Tested live `httpx` POST with session cookie and headers against Zepto BFF search endpoint (`https://bff-gateway.zepto.com/user-search-service/api/v3/search`). CloudFront AWS WAF returns `HTTP 202` with `x-amzn-waf-action: challenge`. In accordance with ethical scraping guidelines, no CAPTCHA/WAF bypass or TLS fingerprint impersonation was attempted.
  - **HAR Replay**: All 30 searches (3 localities × 10 keywords) ingested cleanly from three fresh full-session HAR captures in `private/` (`zepto_koramangala_all.har`, `zepto_whitefield_all.har`, `zepto_yelahanka_all.har`), producing 1,155 rows with real store UUIDs, UTC request timestamps, and 1,155 populated units available from `availableQuantity`.

---

## 7. LLM Evaluation & Ask-Box Grounding Benchmark

The QuickShelf Ask-Box implements a multi-provider semantic intelligence desk with strict numeric grounding verification and automatic deterministic fallback.

Full detailed benchmark report: [`eval/results_llm.md`](file:///d:/Netr%20Assignment/eval/results_llm.md)  
Live 5-query chat proof: [`eval/ui_chat_proof.json`](file:///d:/Netr%20Assignment/eval/ui_chat_proof.json)

### Provider Benchmark Summary Table

| Provider | Model | Test Mode | Queries | Answered by LLM | Refusals | Fallbacks | Pass Rate | Status / Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Google Gemini** | `gemini-3.5-flash-lite` | Live API | 45 | 35 | 10 | 0 | **100.0%** (45/45) | **PASS**: Full multi-turn tool calling, 0 failures, 100% grounded under `EVAL_REQUIRE_LLM=1`. |
| **Groq** | `llama-3.3-70b-versatile` | Live API | 45 | Untested (Throttled) | - | - | N/A | **THROTTLED**: Free-tier rate limits returned HTTP 429; safely routed to deterministic fallback. |
| **OpenAI** | `gpt-4o` | Unit Mock | 27 | N/A | N/A | N/A | **100.0%** (Mock) | **VERIFIED VIA MOCK**: Tested via `tests/test_adapters.py` with mocked OpenAI function calling. |
| **Anthropic** | `claude-3-5-sonnet` | Unit Mock | 27 | N/A | N/A | N/A | **100.0%** (Mock) | **VERIFIED VIA MOCK**: Tested via `tests/test_adapters.py` with mocked Claude tool use blocks. |
| **Deterministic Fallback** | Semantic Engine | Local SQLite | 45 | 0 | 10 | 35 | **100.0%** (45/45) | **PASS**: Instant (<5ms), 100% offline, zero network or API key required. |

### UI Fallback Visibility
When an external LLM is unconfigured or unavailable, the web interface (`src/web/static/index.html`) visibly badges answers with an amber indicator:
`Deterministic Fallback (LLM Unavailable)`
ensuring total transparency regarding whether an answer was generated by generative AI or the deterministic semantic ruleset.

