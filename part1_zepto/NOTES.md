# Zepto Reverse-Engineered Crawl Technical Notes (Part 1)

This report documents how quick-commerce search data was obtained, reverse-engineered, validated, and normalized for Zepto across three Bengaluru delivery localities for 10 target keywords.

## 1. How the Data Was Obtained
Data was captured via authenticated browser session replay across three Bengaluru delivery addresses: Koramangala 5th Block (560095), Whitefield (560066), and Yelahanka (560064), preserved in `private/`.

Per `provenance.json`, 100% of the 1,155 exported rows in `zepto_results.csv` originate from HAR replay (0 live). Direct `httpx` calls returned `HTTP 202 Accepted` with `x-amzn-waf-action: challenge` from CloudFront AWS WAF. TLS fingerprinting is suspected but unconfirmed; per instructions, no CAPTCHA bypass or TLS spoofing was attempted.

Address selection in Zepto is stateful: geocoded coordinates resolve to dark-store clusters transmitted via HTTP headers (`store_id`, `store_ids`, `store_serviceability`). Search queries call Zepto's BFF endpoint `POST https://bff-gateway.zepto.com/user-search-service/api/v3/search` with JSON payload `{"query": ..., "pageNumber": 0, "mode": "TYPED"}`. The crawler ingests these responses, preserves request `startedDateTime` as UTC ISO-8601 timestamps, and extracts real dark-store UUIDs.

## 2. Extraction & Validation Rules
All data was verified via `part1_zepto/validate.py` (documented in `part1_zepto/docs/part1_validation.md`):
- **Position Definition**: Defined sequentially as top-level product cards plus sub-items from nested grid container rows (`item["items"]`), in exact response layout order (1 to N without gaps). Traversing nested container rows yields 31–48 items per search (1,155 total rows).
- **Units Available**: Populated directly from Zepto's numeric `productResponse.availableQuantity` (or `productVariant.quantity`) across all 1,155 rows (100% populated, 0 blanks).
- **Price Sanity**: Asserted $\text{price} > 0$ and $\text{price} \le \text{MRP}$ across all rows.
- **Store Clustering & Dynamic IDs**: Multiple store UUIDs per locality reflect multi-store fulfillment declared in `store_serviceability` headers (e.g. primary dark store `796c71f3` in Koramangala, `4e507e91` in Whitefield, and `99949ff5` in Yelahanka; secondary/tertiary stores fulfill bakery or specialty SKUs). In Yelahanka, Zepto dynamically assigned `99949ff5` as primary in the all-keyword session compared to `3123bc8b` in the older session.

## 3. Scope Limitations
- **Pagination**: Only the first page (`pageNumber: 0`) of each search was captured during the browser session. Deeper pages were not loaded.

## 4. Live Spot-Check Observation
Manual spot-checks on Zepto across 4 searches (`protein bar`, `peanut butter`, `cold coffee`, `greek yogurt`) confirmed direct parity with our dataset. In the top visible fold (positions 1–4), 3 of 4 items carried the visual "Ad" badge on `peanut butter` and `cold coffee` (and 4 of 4 on `protein bar` and `greek yogurt`), directly matching positions 1–3 in the CSV. Across the entire page 1 scroll, the live UI displayed 18–25 active ad badges, corroborating the CSV's 20–33 extracted sponsored items.
