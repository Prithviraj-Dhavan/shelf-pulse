# QuickShelf Mock API — Empirical Probe Findings

This report documents the empirical findings from probing the local QuickShelf mock server (`http://127.0.0.1:8765`), executed via `scripts/probe_quickshelf.py`. These findings validate the operational conditions that the crawler, storage layer, and data quality checks must handle.

---

## 1. Discovery Endpoints

### 1.1 Store Discovery (`GET /v1/stores`)
- Returns **12 stores** distributed across two cities: **Bengaluru** and **Pune**.
- Stores S01 through S08 are in Bengaluru; S09 through S12 are in Pune.
- Coordinates, IDs, and city metadata are dynamic and discoverable:
  - `S01`: Koramangala (Bengaluru) — `lat: 12.9352, lng: 77.6245`
  - `S02`: HSR Layout (Bengaluru) — `lat: 12.9121, lng: 77.6446`
  - `S03`: Indiranagar (Bengaluru) — `lat: 12.9719, lng: 77.6412`
  - `S04`: Whitefield (Bengaluru) — `lat: 12.9698, lng: 77.7500`
  - `S05`: Bellandur (Bengaluru) — `lat: 12.9260, lng: 77.6762`
  - `S06`: JP Nagar (Bengaluru) — `lat: 12.9063, lng: 77.5857`
  - `S07`: Indiranagar 100ft Rd (Bengaluru) — `lat: 12.9719, lng: 77.6412` (**identical coordinates to S03**)
  - `S08`: Malleshwaram (Bengaluru) — `lat: 13.0031, lng: 77.5643`
  - `S09`: Kothrud (Pune) — `lat: 18.5074, lng: 73.8077`
  - `S10`: Viman Nagar (Pune) — `lat: 18.5679, lng: 73.9143`
  - `S11`: Baner (Pune) — `lat: 18.5590, lng: 73.7868`
  - `S12`: Wakad (Pune) — `lat: 18.5987, lng: 73.7688`

### 1.2 Keyword Discovery (`GET /v1/keywords`)
- Returns **12 keywords** with monthly search volumes ranging from 2,400 to 92,000:
  - `protein bar` (92,000)
  - `peanut butter` (71,000)
  - `oats` (64,000)
  - `muesli` (38,000)
  - `whey protein` (33,000)
  - `dark chocolate` (29,000)
  - `granola` (18,000)
  - `energy bar` (16,000)
  - `protein cookies` (9,000)
  - `trail mix` (7,000)
  - `protein shake` (6,500)
  - `matcha powder` (2,400)

---

## 2. Server Behavior & Failure Modes

### 2.1 Rate Limiting (Token Bucket)
- **Mechanism**: The server enforces a token bucket with rate ~12 req/s and burst capacity 12.
- **Empirical Observation**: When firing a burst of 25 consecutive requests, the first 12 succeed, after which the server responds with **HTTP 429 Too Many Requests**.
- **Headers**: Includes `Retry-After: <seconds>` (values observed: 1, 2, or 3 seconds).
- **Crawler Design Implication**:
  1. Maintain an internal pacer keeping client request rate strictly $\le 9$ req/s globally across all worker threads.
  2. Implement an adaptive global pause that intercepts any `429` response and halts all outgoing workers for `Retry-After` seconds + a 500ms jitter buffer.

### 2.2 Random HTTP 500 Errors
- **Frequency**: ~3% of search requests return `HTTP 500 Internal Server Error` with `{"error": "internal"}`.
- **Crawler Design Implication**:
  - Implement exponential backoff with full jitter: $t_{\text{wait}} = \text{random}(0, \min(cap, base \times 2^{\text{attempt}}))$.
  - Cap retries at 4 attempts. If all fail, mark the task as `failed` in `crawl_task` with the error logged.

### 2.3 Silent Failures ("Soft Empties") vs Legitimate Empties
- **Silent Failure (Soft Empty)**:
  - ~4% of requests return **HTTP 200** with `{"store_id": ..., "keyword": ..., "day": ..., "page": ..., "has_next": false, "results": []}`.
  - **Crucial Distinction**: The response **omits the `"total"` field entirely**.
  - According to `QUICKSHELF_API.md`: `"total is always present on a valid response"`.
  - **Verdict**: Any HTTP 200 response lacking `"total"` is an invalid response and must be retried.
- **Legitimate Empty Search**:
  - In Pune (stores S09, S10, S11, S12), searching for `matcha powder` returns HTTP 200 with:
    `{"store_id": "S09", "keyword": "matcha powder", "day": "...", "page": 1, "total": 0, "has_next": false, "results": []}`.
  - The `"total": 0` field is explicitly present, confirming that matcha is simply not catalogued or sold in Pune dark stores.
  - **Verdict**: Marked as `empty_confirmed` in `crawl_task`, never retried unnecessarily.

### 2.4 Upstream Failures (HTTP 502) on Specific Store-Days
- **Empirical Observation**: On `2026-11-09` for store `S02`, page 1 succeeds with valid 8 results, but page 2 consistently returns **HTTP 502 Bad Gateway** (`{"error": "upstream_unavailable"}`).
- **Crawler Design Implication**:
  - Bound retries for upstream 502 errors to 3 attempts.
  - Do **not** fail the entire task or discard Page 1!
  - Record the task status as `partial` with `pages_expected: 3, pages_got: 1`.
  - Store Page 1 listings into the database so first-screen metrics (positions 1–8) are preserved, while second/third screen aggregations treat this cell as partial.

### 2.5 Slow Store Stalls (Multi-Second Delays)
- **Empirical Observation**: Store **S10** (Viman Nagar, Pune) exhibits deliberate 8-second stalls on approximately 30% of requests. Maximum latency recorded during probe was **8.027 seconds**.
- **Crawler Design Implication**:
  - Default client read timeout set to **15.0 seconds** (well above the 8s sleep).
  - Use **8 concurrent worker threads** in the crawl pool so slow requests to S10 do not block searches for the other 11 stores.

### 2.6 Identity Verification & Moved Stores
- **Empirical Observation**: The response body returns `"store_id": ...`. Under normal conditions this matches the requested store. However, quick-commerce dark stores occasionally relocate or route to alternative fulfillment centers.
- **Crawler Design Implication**:
  - Validate: `response["store_id"] == requested_store`.
  - If mismatch occurs, do not write the listing under the requested store. Quarantine the mismatch and flag the cell in `dq_result`.

### 2.7 Duplicate Store Pair Discovery
- **Empirical Observation**:
  - Store `S03` (Indiranagar, `12.9719, 77.6412`) and `S07` (Indiranagar 100ft Rd, `12.9719, 77.6412`) share identical coordinates.
  - Comparing SERP product listings across all 14 sample query combinations yielded **100% identical product order, pricing, and stock status** between S03 and S07.
- **Storage & Metrics Implication**:
  - `S07` is an alias/duplicate of `S03`.
  - The storage schema must map `S07 -> S03` in `canonical_store` with `is_duplicate = 1`.
  - Metric aggregations must query canonical stores to prevent Indiranagar from receiving 2x weight relative to other dark stores.
