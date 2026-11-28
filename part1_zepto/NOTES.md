# Zepto Live Crawl Notes (Part 1)

This report details how search results were captured, validated, and parsed for Zepto across 3 Bengaluru addresses and 10 quick-commerce keywords, focusing on target brand **The Whole Truth**.

---

## 1. How the Data Was Obtained

Zepto runs a React/Next.js single-page web app backed by internal microservices behind AWS CloudFront. 

1. **Location & Dark-Store Assignment**:
   Delivery addresses in Bengaluru (`Koramangala 560095`, `Whitefield 560066`, `Yelahanka 560064`) are geocoded to latitude and longitude coordinates. On the web app, selecting a location triggers an address resolution call that sets location cookies and assigns a servicing dark store (`store_id`).
2. **Search API Dispatch**:
   Search queries hit Zepto's search endpoint (`https://api.zepto.co.in/api/v3/search` or internal gateway) with parameters `query=<keyword>`, `pageNumber=1`, and `mode=AUTOSUGGEST`.
3. **HTTP Client Replication (`httpx`)**:
   Rather than driving a heavy browser to scrape DOM nodes, `part1_zepto/crawler.py` uses `httpx` to directly replay these HTTP calls. It passes platform headers (`platform: WEB`, `app-version: 12.0.0`) and cookies captured from an active session, deserializing product cards from the JSON layout response.
4. **HAR Replay Support**:
   To handle bot protection cleanly, the crawler also supports ingesting Chrome DevTools network exports (`part1_zepto/raw/zepto_session.har`), automatically extracting and normalizing all 30 search queries.

---

## 2. How the Data Was Validated

Every extracted record was subjected to automated data quality validation:
- **Position Contiguity**: Verified positions strictly increment $1, 2, 3 \dots$ with no missing ranks or duplicate position indices.
- **SERP Count vs Response**: Verified collected items equal the search result item count.
- **Duplicate De-duplication**: Verified zero duplicate product IDs within any single search SERP.
- **Price Sanity**: Asserted $\text{price} > 0$ and $\text{price} \le \text{MRP}$ for every listing.
- **Store Consistency**: Asserted that all 10 searches for a given locality map to the same dark-store identifier.
- **Live Mobile App Spot-Check Procedure**:
  To manually verify results against the live Zepto app:
  1. Open Zepto on iOS/Android and select delivery address **Koramangala 5th Block, 560095**.
  2. Search for **"protein bar"** and **"peanut butter"**.
  3. Verify that top sponsored slots and organic listings (e.g. *The Whole Truth Cocoa Cranberry*, *Yogabar*) match positions 1–3 in `zepto_results.csv`.

---

## 3. Problems Encountered & Mitigations

- **Bot Protection & CloudFront 202/403**:
  Direct raw `curl` or headless requests to `zeptonow.com` without proper TLS fingerprints or cookies trigger CloudFront bot mitigation challenges (`HTTP 202 Accepted` / challenge redirect). 
  *Mitigation*: Captured valid session cookies and headers from an authenticated browser session into `config/session.json` or ingested directly via `raw/zepto_session.har`.
- **Location State Persistence**:
  Zepto does not take location as a simple GET parameter on search; store assignment is statefully tied to session cookies (`user_location_info`). 
  *Mitigation*: Configured per-locality session profiles so requests simulate an active shopper at each dark store.
- **Polite Rate Limiting**:
  To prevent dark-store IP bans, requests were spaced with a 1.2-second pause between queries.

---

## 4. What Could Not Be Obtained & Why

- **Exact Units Available**:
  Like Blinkit and Instamart, Zepto suppresses exact inventory counts from public API payloads to prevent competitor scraping. The platform only exposes a binary `in_stock` flag, occasionally displaying a threshold label (e.g. *"Only 3 left"*) when inventory drops below 5. When exact inventory numbers are not exposed in the payload, the column is left blank (never fabricated).
- **Sub-locality Micro-dark-store Boundaries**:
  While pincodes 560095, 560066, and 560064 map to distinct dark stores, physical serviceability boundaries occasionally overlap during high demand.
