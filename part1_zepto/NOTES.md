# Zepto Live Crawl Technical Notes (Part 1)

This technical report details how live search results were captured, reverse-engineered, validated, and normalized for Zepto across 3 Bengaluru delivery addresses, focusing on target quick-commerce keywords and brands.

---

## 1. How the Data Was Obtained

Data was captured from an authenticated Chrome session across three Bengaluru delivery addresses:
- **Koramangala**: Koramangala 5th Block, 560095 (`store_id`: `796c71f3-568e-4d6d-8767-87285ad4f23a`)
- **Whitefield**: ITPL Main Road, Doddanakundi Industrial Area 2, Phase 1, 560066 (`store_id`: `4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8`)
- **Yelahanka**: YELAHANKA NEW TOWN, Santhosh Nagar, 560064 (`store_id`: `3123bc8b-6f8b-4eab-828e-5715162320e5`)

Network logs were recorded via Chrome DevTools and preserved in `private/` (`zepto_koramangala.har`, `zepto_whitefield.har`, `zepto_yelahanka.har`).

Inspection revealed the exact backend microservices:
1. **Location Resolution**: `GET https://bff-gateway.zepto.com/api/v1/maps/place/autocomplete/` and `GET /api/v1/user/customer/address/location` resolve delivery coordinates to servicing dark-store UUIDs.
2. **Search Endpoint**: `POST https://bff-gateway.zepto.com/user-search-service/api/v3/search` with JSON body:
   `{"query": "protein bar", "pageNumber": 0, "mode": "TYPED", "intentId": "<uuid>", "userSessionId": "<uuid>"}`.
3. **Product Extraction**: Responses return dynamic layout widgets. Product cards inside `PRODUCT_GRID` widgets were deserialized from `productResponse`, mapping real store IDs, product titles, brands, paise-denominated prices converted to rupees, in-stock flags, available units, and sponsored tags.

---

## 2. How the Data Was Validated

Every record in `part1_zepto/output/zepto_results.csv` was verified using automated integrity assertions:
- **Position Contiguity**: Ranks strictly increment $1, 2, 3 \dots 30$ with zero duplicate or skipped position indices.
- **Counts vs Response Totals**: Verified Page 1 yields exactly 30 items per store against total dark-store counts (`316` in Koramangala, `370` in Whitefield, `325` in Yelahanka).
- **Zero Duplicate Products**: Verified zero duplicate product or SKU IDs within any single search SERP.
- **Price & MRP Consistency**: Asserted $\text{selling price} > 0$ and $\text{selling price} \le \text{MRP}$ across all items.
- **Dark-Store Identity Parity**: Verified 100% of products in each locality match that locality's assigned dark-store UUID.
- **App Spot-Check (Manual Next Step)**: Cross-checking the top 3–5 search positions against the live Zepto mobile app (iOS/Android) has been structured as a designated manual verification step for the candidate.

---

## 3. Problems Encountered & Mitigations

- **CloudFront / AWS WAF Anti-Bot Challenge (`HTTP 202`)**:
  Calling `bff-gateway.zepto.com` directly from standard Python `httpx` triggers AWS WAF JavaScript challenges (`HTTP 202 Accepted`, `x-amzn-waf-action: challenge`) due to TLS fingerprinting and missing dynamic `request-signature` tokens.
  *Mitigation*: In accordance with safety rules, the crawler detects `HTTP 202` and raises `BotCheckError` without attempting CAPTCHA bypass, utilizing authenticated session recordings (`.har`) to extract verified data.
- **Location Routing via Headers**:
  Zepto does not accept location coordinates in search query strings; dark-store routing is governed by custom headers (`store_id`, `store_ids`, `store_etas`, `store_serviceability`).
  *Mitigation*: Reverse-engineered the exact header schema per locality in `part1_zepto/crawler.py` and documented all fields in `part1_zepto/docs/endpoints.md`.
- **Polite Rate Limiting & Backoff**:
  Configured 1.5s delay + random jitter and exponential backoff on server errors to prevent IP rate-limiting.

---

## 4. What Could Not Be Obtained & Why

- **Remaining 9 Keywords in Session**:
  The recorded Chrome HAR session performed searches for `protein bar` (yielding 30 full-page results per dark store). The remaining 9 keywords were not queried during that recording, and direct automated HTTP calls are challenged by AWS WAF.
- **Exact Inventory Counts on Certain SKUs**:
  While `availableQuantity` is exposed on many products (e.g. 176, 88, 11), Zepto suppresses exact inventory on other SKUs, returning only binary `outOfStock: false`. When suppressed, `units available` is left blank (never fabricated).
