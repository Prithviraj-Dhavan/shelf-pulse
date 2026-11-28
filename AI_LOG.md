# AI_LOG.md — Review Corrections & Technical Disagreements

This log documents every point during development where an initial output, design choice, or implementation strategy was identified as wrong, risky, or over-engineered, and subsequently corrected during review.

---

### Entry 1: Python Runtime & WindowsApps Sandboxing
- **Context**: Virtual environment creation on Windows.
- **Initial Plan / Output**: Rely on default `python.exe` located at `AppData\Local\Microsoft\WindowsApps`.
- **Why It Was Risky / Wrong**: Windows Store app execution aliases invoke binaries inside restricted `WindowsApps` directories, which fail with permission errors under sandboxed execution.
- **Correction**: Installed standalone official CPython 3.12 via `uv` into standard user application directory (`~/.local/bin` and `AppData/Roaming/uv/python`). Rebuilt virtual environment with standalone CPython so all tests and crawler runs execute cleanly in standard sandbox without permissions friction.

---

### Entry 2: Rate Limiter 429 Handling — Global Pause vs Per-Worker Sleep
- **Context**: Concurrency across 8 worker threads against QuickShelf's 12 req/s token bucket.
- **Initial Plan / Output**: When a worker receives HTTP 429 with `Retry-After`, that worker sleeps locally while other workers continue dispatching requests.
- **Why It Was Risky / Wrong**: QuickShelf's token bucket is global across all requests. If one thread sleeps but the other 7 threads keep firing, they immediately hit 429s in a thundering herd, cascading into server exhaustion and elevated error counters on `/health`.
- **Correction**: Implemented a global synchronization pause in `src/crawler/rate_limiter.py` (`RateLimiter.pause(seconds)`). When any thread encounters a 429, it sets a global `pause_until` timestamp with jitter. All worker threads immediately block before making network calls until the server's bucket has refilled.

---

### Entry 3: Silent Failures — Missing 'total' vs Legitimate 'total: 0'
- **Context**: Server returns HTTP 200 with empty `results: []`.
- **Initial Plan / Output**: Treat any HTTP 200 with `results: []` as an empty search and complete the task.
- **Why It Was Risky / Wrong**: QuickShelf intentionally simulates silent failure bugs: ~4% of responses return 200 with empty results and omit the `"total"` field entirely. Real empty searches (e.g. matcha powder in Pune) explicitly return `"total": 0`. Treating soft empties as successful would discard ~4% of valid data silently.
- **Correction**: Implemented strict response validation in `crawler.py`:
  - `if "total" not in data`: classified as a silent failure / soft empty; backoff with jitter and retry.
  - `elif data.get("total") == 0`: classified as `empty_confirmed` and completed immediately.

---

### Entry 4: Upstream 502 Errors — Partial Retention vs Whole-Task Failure
- **Context**: Store S02 on 2026-11-09 throws persistent 502 errors on page 2.
- **Initial Plan / Output**: Fail the entire task and discard all fetched listings if page 2 fails after retries.
- **Why It Was Risky / Wrong**: Page 1 contains positions 1 through 8 (the first screen). Brand managers care primarily about first-screen visibility. Discarding Page 1 when Page 2 fails throws away 100% of the morning visibility measurement for that store-keyword.
- **Correction**: Bounded 502 retries to 3 attempts. When page 2 fails, the task is marked `status = "partial"`, `pages_expected = 3, pages_got = 1`. Page 1 listings are committed to SQLite. Downstream metrics use Page 1 for first-screen analytics while reporting the cell as `partial` in coverage.

---

### Entry 5: Duplicate Store Double-Counting
- **Context**: Stores S03 (Indiranagar) and S07 (Indiranagar 100ft Rd).
- **Initial Plan / Output**: Aggregate visibility by averaging across all store IDs returned by `/v1/stores`.
- **Why It Was Risky / Wrong**: S03 and S07 share identical latitude/longitude and return identical SERP product rankings across all queries. Averaging across raw store IDs gives Indiranagar dark store twice the weight of other dark stores.
- **Correction**: Implemented `DuplicateStoreCheck` which detects identical coordinates + identical SERP fingerprints across queries, mapping `S07 -> S03` in `canonical_store` with `is_duplicate = 1`. All analytical views and metric aggregations group by `canonical_store_id`.

---

### Entry 6: Numeric Grounding Verifier Collection Bounds
- **Context**: Automated verification of assistant answers against tool outputs in `eval/run_eval.py`.
- **Initial Plan / Output**: Extract numbers only from leaf values in the tool output JSON.
- **Why It Was Risky / Wrong**: When the assistant answered dimension questions (e.g. "We track 12 stores and 12 keywords"), the tool output contained arrays of 12 objects, but the integer `12` was not a scalar field inside the object. The verifier flagged `12` as ungrounded even though the list had length 12.
- **Correction**: Enhanced `list_dimensions` to expose explicit `total_stores`, `total_cities`, and `total_keywords` counts, and updated `extract_numbers_from_obj` to automatically include collection lengths (`len(list)`). All 45/45 golden tests now pass with 100% grounding.
