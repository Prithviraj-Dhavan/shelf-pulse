# DECISIONS.md — Netr Founding Engineer Take-Home

This document records the architectural choices, trade-offs, open questions with chosen assumptions, and a numbered deliverables checklist for the Netr Founding Engineer take-home.

---

## 1. Numbered Checklist of Requirements & Deliverables

### Part 2: Peakfuel Pipeline (End-to-End)
- [x] **1. Probe & Empirical Verification (`docs/probe_findings.md`)**
  - [x] 1.1 Empirically probe `/v1/stores`, `/v1/keywords`, `/v1/search`, `/health`.
  - [x] 1.2 Verify token-bucket rate limit (429, `Retry-After` header).
  - [x] 1.3 Verify random 500 errors and backoff behavior.
  - [x] 1.4 Verify silent failures (HTTP 200 with empty results and missing `total` field vs legitimate `total: 0`).
  - [x] 1.5 Verify page bounds (1 to 3, max 8 per page) and position contiguity.
  - [x] 1.6 Verify upstream errors (502) on specific store-days for page > 1.
  - [x] 1.7 Verify slow store latency (~8s delay) and timeout tolerance.
  - [x] 1.8 Verify identity mismatches (response `store_id` != requested `store_id`).
  - [x] 1.9 Verify duplicate store pairs (identical coordinates and SERP fingerprints).

- [x] **2. Storage Layer (`src/storage/`)**
  - [x] 2.1 SQLite with WAL mode (`journal_mode=WAL`, `synchronous=NORMAL`) and foreign keys.
  - [x] 2.2 Schema with tables: `store`, `canonical_store`, `keyword`, `crawl_run`, `crawl_task`, `raw_response`, `listing`, `dq_result`, and daily metric views.
  - [x] 2.3 Compressed raw response storage (`raw_response` with zlib/gzip BLOB).
  - [x] 2.4 Documented rationale: why SQLite here and what replaces it at scale.

- [x] **3. Crawler (`src/crawler/`)**
  - [x] 3.1 Fully config-agnostic: discovers stores, keywords, dates dynamically from the API; never hardcodes store IDs, dates, or keywords (only configurable `TARGET_BRAND=Peakfuel`).
  - [x] 3.2 Crawl order: day-major, newest day first (2026-11-14 down to 2026-11-01).
  - [x] 3.3 Rate limiter: token bucket / rate pacer staying <= 9 req/s global across threads, honoring `Retry-After`.
  - [x] 3.4 Retries on 500/network errors with exponential backoff + jitter (capped attempts).
  - [x] 3.5 Silent failure detection: HTTP 200 without `total` is treated as invalid and retried; `total == 0` is `empty_confirmed`.
  - [x] 3.6 Upstream 502 handling: bounded retries, mark task `partial`, retain page 1 as valid first-screen measurement.
  - [x] 3.7 Slow store resilience: 15s client timeout + ~8 worker threads so slow stores do not block the crawl.
  - [x] 3.8 Identity mismatch handling: echo verification; mismatched responses quarantined.
  - [x] 3.9 Resumability & Atomicity: task status in `crawl_task` (`pending|ok|partial|failed|empty_confirmed`); writes task rows and status in a single SQLite transaction.
  - [x] 3.10 `--retry-failed` flag to re-queue partial and failed tasks.
  - [x] 3.11 `make crawl-resume-demo`: starts crawl, sends `SIGKILL` after N seconds, restarts crawl, asserts row count equality, zero duplicates, and no re-fetching of already completed tasks.

- [x] **4. Data Quality / Checks Layer (`src/checks/`)**
  - [x] 4.1 Unit-tested, modular checks producing rows in `dq_result` and per-cell verdicts (`trusted | partial | untrusted`).
  - [x] 4.2 Coverage checks: planned vs completed tasks, failed, partial.
  - [x] 4.3 SERP integrity checks: collected count == `total`, contiguous positions 1..N, no duplicate products in one SERP, price > 0 and price <= mrp, catalog membership.
  - [x] 4.4 Sponsored distribution anomaly check: flag distribution outliers instead of hardcoded ad positions.
  - [x] 4.5 Temporal anomaly checks: sudden row count drops/spikes, empty SERP rate vs store baseline, missing store-days.
  - [x] 4.6 Canonical store mapping: duplicate stores identified by coordinates + SERP fingerprints.
  - [x] 4.7 Noise-aware stockout rule: distinguish random baseline OOS flicker from concentrated persistent stockouts (>= N consecutive days at a store).
  - [x] 4.8 "What was and wasn't measured" table feeding the dashboard and ask-box.

- [x] **5. Metric Semantic Layer (`docs/metrics.md` and `src/metrics/`)**
  - [x] 5.1 First-screen definition: positions 1 to 8.
  - [x] 5.2 Visibility definition: (Peakfuel slots in 1-8) / 8, split into organic and sponsored.
  - [x] 5.3 Aggregations: ratio of sums, weighting keywords by monthly search volume, using canonical stores, calculated only over trusted/valid cells, reporting coverage alongside metrics.
  - [x] 5.4 Comparisons: latest trusted day vs prior 7-day average, and last 7 days vs previous 7 days.
  - [x] 5.5 Competitor breakdown: slot changes per competitor brand split into organic and sponsored.
  - [x] 5.6 Shared metric module used identically by both dashboard and ask-box.

- [x] **6. The Morning Page (`src/web/`)**
  - [x] 6.1 Fast, responsive, mobile-friendly single morning dashboard at `/` (FastAPI backend + static HTML/vanilla JS).
  - [x] 6.2 Offline-ready: zero external CDNs, hand-crafted SVG / vendored charts, no Node/npm build steps.
  - [x] 6.3 Section 1 — Verdict Line: deterministic (no LLM) first-screen visibility on latest trusted day, delta vs prior 7-day avg, single biggest driver.
  - [x] 6.4 Section 2 — Trend Chart: 14-day visibility split into owned (organic) and rented (sponsored), with untrusted/partial days visually distinct (hatched/gapped), never shown as zero.
  - [x] 6.5 Section 3 — Where We Lost Ground: top movers by keyword x store/city with cause attribution following strict rule order (Out of stock -> Competitor sponsored -> Competitor organic -> Own ad change -> Unexplained). Shows competitor brand and date onset.
  - [x] 6.6 Section 4 — Out of Stock That Shouldn't Be: persistent Peakfuel OOS at stores weighted by keyword search volume.
  - [x] 6.7 Section 5 — Data Trust Strip: coverage %, unmeasured summary, last crawl timestamp, interactive modal for full "not measured" breakdown.
  - [x] 6.8 Section 6 — Docked Ask-Box (Section 5).

- [x] **7. Grounded Ask-Box Assistant (`src/assistant/`)**
  - [x] 7.1 LLM tool-calling over a fixed semantic layer (never free-form SQL, never raw rows).
  - [x] 7.2 Multi-provider adapter (`LLM_PROVIDER`: anthropic | openai | gemini) reading `LLM_API_KEY` and `LLM_MODEL`.
  - [x] 7.3 Graceful fallback: clear, polite notice if no API key is configured.
  - [x] 7.4 System prompt: strictly grounded in tool returns; quotes date range, scope, coverage; relative dates resolved against latest trusted day; refuses unanswerable domains (ad spend, sales, other platforms, forecasts) and prompt injections.
  - [x] 7.5 UI: conversational interface with collapsible "How I got this" panel displaying tool calls, arguments, and returned data.
  - [x] 7.6 Golden evaluation dataset (`eval/golden.yaml`) with >= 30 questions with ground-truth generated by an independent implementation.
  - [x] 7.7 Automated numeric grounding verifier: every number in the response verified against tool outputs.
  - [x] 7.8 >= 10 adversarial/unanswerable test cases.
  - [x] 7.9 `make eval` test runner printing a structured pass/fail table.

### Part 1: Zepto Live Crawl (`part1_zepto/`)
- [x] **8. Zepto Live Crawl**
  - [x] 8.1 3 Bengaluru addresses x 10 keywords = 30 searches.
  - [x] 8.2 Direct HTTP endpoint discovery and replication using `httpx` (no browser scraping).
  - [x] 8.3 Output CSV `part1_zepto/output/zepto_results.csv` with exact columns: `locality, keyword, position, product, brand, sponsored (yes/no), price, in stock, units available, store_id, crawled_at`.
  - [x] 8.4 Clean crawler code with retries, session handling, and raw response samples saved in `part1_zepto/raw/` (scrubbed of PII and auth tokens).
  - [x] 8.5 `part1_zepto/NOTES.md` (max 1 page): endpoint mechanics, validation steps, obstacles encountered, and unmeasured data.

### Root Deliverables & Testing
- [x] **9. Repository & Automation**
  - [x] 9.1 `Makefile` (and Windows `run.bat` / PowerShell scripts) with targets: `setup`, `crawl`, `crawl-resume-demo`, `checks`, `serve`, `eval`, `test`, `all`.
  - [x] 9.2 Unit and integration test suite (`tests/`): crawler faults, resume kill -9, check suite, metric fixtures, API endpoints, ask-box grounding.
  - [x] 9.3 `README.md` structured strictly per requirements.
  - [x] 9.4 `AI_LOG.md` tracking actual review corrections.
  - [x] 9.5 Full session chat logs preserved in `ai_chat_logs/`.

---

## 2. Open Questions and Chosen Assumptions

1. **How should "Today" be defined?**
   - *Assumption*: "Today" is strictly the latest day in the database that has trusted data (per the brief: "latest day with trusted data in the database, never the wall clock"). If the latest crawl day is 2026-11-14 and trusted, "today" = 2026-11-14.
   - *Prior 7 days*: the 7 consecutive calendar days preceding "today" (e.g., 2026-11-07 through 2026-11-13).

2. **How to weight keywords and stores in aggregated visibility?**
   - *Assumption*: Aggregated visibility is calculated as a **ratio of sums**:
     $$\text{Visibility} = \frac{\sum_{\text{cells}} (\text{Peakfuel slots in 1-8}) \times w_{\text{keyword}}}{\sum_{\text{cells}} 8 \times w_{\text{keyword}}}$$
     where $w_{\text{keyword}} = \text{monthly\_searches}$.
   - For stores: QuickShelf provides no per-store search traffic or GMV data. Therefore, within a keyword, all canonical stores are weighted equally. If two stores are canonical duplicates, only one is counted to avoid double-counting that physical trade area.

3. **How to handle Partial cells (e.g. 502 on page 2) in metrics?**
   - *Assumption*: Page 1 contains positions 1 through 8. Therefore, if a task failed on page 2 or 3, but page 1 was successfully fetched, positions 1 through 8 are completely known.
   - For first-screen metrics (positions 1-8), a cell with valid page 1 is usable for first-screen visibility, but flagged as `partial` in coverage reporting.
   - For total search metrics (e.g. full SERP depth), it is marked `partial` and excluded from whole-SERP aggregates.

4. **How to identify duplicate stores from data?**
   - *Assumption*: We examine all store pairs $(S_A, S_B)$ where $\text{distance}(lat_A, lng_A, lat_B, lng_B) == 0$. For candidate pairs, we compare their SERP product order across all keywords and days. If their SERP fingerprints are identical across 100% of matching queries, one is selected as canonical, and the other is mapped to it in `canonical_store`.

5. **How to define Out-of-Stock baseline vs persistent stockout?**
   - *Assumption*: Random noise baseline is observed at ~8% across listings. A single-day OOS for a product is treated as noise. A persistent stockout is defined as: a product is out of stock at a store for $\ge 3$ consecutive days on which the query was measured.

6. **Cause Attribution Priority Order for Lost Ground:**
   - *Assumption*: When Peakfuel loses first-screen slots between the baseline window and latest day for a (keyword, store), we evaluate causes in strict order:
     1. `OUT_OF_STOCK`: Peakfuel product(s) previously in top 8 became out-of-stock.
     2. `COMPETITOR_SPONSORED`: Competitor gained sponsored slots in positions 1-8 that Peakfuel held or could occupy.
     3. `COMPETITOR_ORGANIC`: Competitor gained organic slots in positions 1-8 displacing Peakfuel.
     4. `OWN_AD_CHANGE`: Peakfuel had sponsored slots previously that were dropped/not renewed.
     5. `UNEXPLAINED`: Rank shifts not attributable to the above.

7. **LLM Provider and Fallback:**
   - *Assumption*: The application reads `LLM_PROVIDER` (default `gemini`, supporting `anthropic`, `openai`, `gemini`), `LLM_API_KEY`, and `LLM_MODEL`. If `LLM_API_KEY` is not present, the web app and all metrics remain 100% functional, and the ask-box UI renders an informational banner: "No LLM API key configured. Set LLM_API_KEY to enable AI chat."

---

## 3. Proposed Architecture

```
                  +-----------------------------------+
                  |   QuickShelf Mock Platform        |
                  |   (http://127.0.0.1:8765)         |
                  +-----------------+-----------------+
                                    | HTTP (rate-limited, chaotic)
                                    v
+-----------------------------------------------------------------------+
|  Stage 1: Resumable Polite Crawler (src/crawler/)                     |
|  - Token Bucket rate pacer (<=9 req/s) + Retry-After honor            |
|  - Worker Thread Pool (8 workers, 15s timeout)                        |
|  - Day-major, newest day first crawl planner                          |
|  - Identity verification & soft-empty retry                           |
|  - Atomic per-task SQLite transaction                                 |
+-----------------------------------+-----------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|  Stage 2: Storage Layer (SQLite WAL mode: data/quickshelf.db)        |
|  - Tables: store, canonical_store, keyword, crawl_run, crawl_task,    |
|            raw_response, listing, dq_result                           |
|  - Pre-computed views for daily canonical first-screen metrics        |
+-----------------------------------+-----------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|  Stage 3: Data Quality & Trust Engine (src/checks/)                   |
|  - Unit checks: Coverage, SERP completeness, Price/MRP sanity,        |
|    Catalogue validity, Sponsored distribution outliers, Anomalies     |
|  - Canonical store resolution & Noise-aware OOS classifier            |
|  - Verdict per (day, store, keyword): trusted | partial | untrusted   |
+-----------------------------------+-----------------------------------+
                                    |
                                    v
+-----------------------------------------------------------------------+
|  Shared Semantic Metric Layer (src/metrics/)                          |
|  - First-screen visibility (organic vs sponsored)                     |
|  - Ratio-of-sums search-weighted aggregations                         |
|  - Prior 7-day & Week-over-Week comparisons                           |
|  - Competitor slot shifts & Cause-attribution engine                  |
+-------------------+-------------------------------+-------------------+
                    |                               |
                    v                               v
+-----------------------------------+   +-------------------------------+
|  Stage 4: Morning Dashboard       |   |  Stage 5: Grounded Ask-Box    |
|  (FastAPI + Static HTML/SVG)      |   |  (src/assistant/)             |
|  - 30-second brand manager view   |   |  - Fixed tool-calling layer   |
|  - Verdict line (deterministic)   |   |  - Provider adapter (Gemini/  |
|  - 14-day owned/rented trend      |   |    OpenAI/Anthropic)          |
|  - Where we lost ground + causes  |   |  - Strict grounding & bounds  |
|  - High-impact persistent OOS     |   |  - "How I got this" audit tray|
|  - Data trust & unmeasured strip  |   |  - Automated numeric verifier |
+-----------------------------------+   +-------------------------------+
```

---
*Created on 2026-11-27. Checklist will be updated and ticked as each deliverable is completed.*
