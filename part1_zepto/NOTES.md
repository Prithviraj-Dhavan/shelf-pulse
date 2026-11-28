# Zepto Reverse-Engineered Crawl Technical Notes (Part 1)

This report documents how quick-commerce search data was obtained, reverse-engineered, validated, and normalized for Zepto across three Bengaluru delivery localities for 10 target keywords.

## 1. How the Data Was Obtained
Data was obtained via HAR session replay captured from an authenticated Chrome session across three Bengaluru addresses: Koramangala 5th Block (560095), Whitefield ITPL Main Road (560066), and Yelahanka New Town (560064). All network traffic was preserved in `private/` (`zepto_koramangala_all.har`, `zepto_whitefield_all.har`, `zepto_yelahanka_all.har`).

As recorded in `provenance.json`, 100% of the 1,155 exported rows in `zepto_results.csv` originate from HAR replay (0 from live calls). Live HTTP calls via `httpx` returned an `HTTP 202 Accepted` response with header `x-amzn-waf-action: challenge` from CloudFront AWS WAF. While TLS fingerprinting is strongly suspected as the trigger, this cause remains an unconfirmed hypothesis. Per safety instructions, no CAPTCHA solving, challenge-bypassing, or TLS impersonation was attempted.

Address selection in Zepto is stateful: geocoded coordinates resolve to dark-store clusters transmitted via HTTP headers (`store_id`, `store_ids`, `store_serviceability`). Search queries call Zepto's BFF endpoint `POST https://bff-gateway.zepto.com/user-search-service/api/v3/search` with JSON payload `{"query": ..., "pageNumber": 0, "mode": "TYPED"}`. The crawler ingests these responses, preserves request `startedDateTime` as UTC ISO-8601 timestamps, and extracts real dark-store UUIDs.

## 2. Extraction & Validation Rules
All data was verified via `part1_zepto/validate.py` (documented in `part1_zepto/docs/part1_validation.md`):
- **Position Definition**: Defined sequentially as top-level product cards plus sub-items from nested grid container rows (`item["items"]`), in exact response layout order (1 to N without gaps). Traversing nested container rows yields 31–48 items per search (1,155 total rows).
- **Units Available**: Populated directly from Zepto's numeric `productResponse.availableQuantity` (or `productVariant.quantity`) across all 1,155 rows (100% populated, 0 blanks).
- **Price Sanity**: Asserted $\text{price} > 0$ and $\text{price} \le \text{MRP}$ across all rows.
- **Store Clustering & Dynamic IDs**: Multiple store UUIDs per locality reflect multi-store fulfillment declared in `store_serviceability` headers (e.g. primary dark store `796c71f3` in Koramangala, `4e507e91` in Whitefield, and `99949ff5` in Yelahanka; secondary/tertiary stores fulfill bakery or specialty SKUs). In Yelahanka, Zepto dynamically assigned `99949ff5` as primary in the all-keyword session compared to `3123bc8b` in the older session.

## 3. Scope Limitations
- **Pagination**: Only the first page (`pageNumber: 0`) of each search was captured during the browser session. Deeper pages were not loaded.

## SPOT-CHECK (to be written by Prithviraj after he does it)
