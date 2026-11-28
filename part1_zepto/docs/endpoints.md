# Zepto Reverse-Engineered API Endpoints & Protocol Specification

This document records the exact HTTP endpoints, headers, JSON payload structures, pagination rules, and dark-store routing mechanics discovered from real Chrome DevTools HAR session recordings (`private/zepto_koramangala_all.har`, `private/zepto_whitefield_all.har`, `private/zepto_yelahanka_all.har`).

All field names and schemas are quoted directly from the real platform payloads.

---

## 1. Delivery Location & Dark-Store Assignment Flow

Zepto's single-page web app (`www.zepto.com`) does not pass location as a single latitude/longitude parameter on search. Instead, dark-store routing is determined prior to searching and carried statefully via request headers on subsequent API calls.

### 1.1 Address Autocomplete (`GET /api/v1/maps/place/autocomplete/`)
- **URL**: `https://bff-gateway.zepto.com/api/v1/maps/place/autocomplete/`
- **Method**: `GET`
- **Query Parameters**:
  - `place_name`: e.g. `Koramangala 5th Block 560095`
  - `user_latitude`: e.g. `12.9750711` (optional reference coordinate)
  - `user_longitude`: e.g. `77.7107273`
- **Response Structure (Real JSON Keys)**:
  - `status`: `"OK"`
  - `predictions`: Array of prediction objects:
    - `description`: `"Koramangala, 1st A Main Road, KHB Colony, 5th Block, Koramangala, Bengaluru, Karnataka 560095, India"`
    - `place_id`: Google Places / Zepto place identifier (e.g. `"ChIJES0iIwAVrjsRGA2pIPR2zXg"`)

### 1.2 Geocode & Coordinates Resolution (`GET /api/v1/maps/place/details/`)
- **URL**: `https://bff-gateway.zepto.com/api/v1/maps/place/details/`
- **Method**: `GET`
- **Query Parameters**:
  - `place_id`: Place ID resolved from autocomplete
- **Response Structure (Real JSON Keys)**:
  - `result.geometry.location.lat`: Decimal latitude
  - `result.geometry.location.lng`: Decimal longitude
  - `result.address_components`: Administrative bounds and postal code

### 1.3 Reverse-Geocode & Serviceability (`GET /api/v1/user/customer/address/location`)
- **URL**: `https://bff-gateway.zepto.com/api/v1/user/customer/address/location`
- **Method**: `GET`
- **Query Parameters**:
  - `latitude`: e.g. `12.9750711`
  - `longitude`: e.g. `77.7107273`
- **Response Structure (Real JSON Keys)**:
  - `label`: Locality name (e.g. `"Dodda Nekkundi"`, `"Yelahanka Satellite Town"`)
  - `formattedAddress`: Clean delivery string
  - `shortAddress`: Compact label

### 1.4 Servicing Dark-Store Mapping (Extracted Store UUIDs)
From the address resolution, Zepto maps the customer coordinates to dark-store cluster identifiers passed in the headers of all downstream search calls:
- **Koramangala 5th Block (560095)**:
  - Primary Dark Store ID (`store_id`): `796c71f3-568e-4d6d-8767-87285ad4f23a`
  - Secondary Store ID: `843e630a-7896-462d-b7cf-712140483ed3`
  - `store_etas`: `{"796c71f3-568e-4d6d-8767-87285ad4f23a": 13, "843e630a-7896-462d-b7cf-712140483ed3": 24}`
- **Whitefield / ITPL Main Road (560066)**:
  - Primary Dark Store ID (`store_id`): `4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8`
  - Secondary Store ID: `843e630a-7896-462d-b7cf-712140483ed3`
  - `store_etas`: `{"4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8": 11, "843e630a-7896-462d-b7cf-712140483ed3": 20}`
- **Yelahanka New Town (560064)**:
  - Primary Dark Store ID (`store_id`): `3123bc8b-6f8b-4eab-828e-5715162320e5`
  - Secondary Store ID: `07a6d7c0-aea9-434c-846e-9308e495db6a`
  - `store_etas`: `{"3123bc8b-6f8b-4eab-828e-5715162320e5": 6, "07a6d7c0-aea9-434c-846e-9308e495db6a": 28}`

---

## 2. Search API Endpoint Specification

Search queries hit Zepto's BFF (Backend For Frontend) Search Service.

- **URL**: `https://bff-gateway.zepto.com/user-search-service/api/v3/search`
- **Method**: `POST`
- **Content-Type**: `application/json`

### 2.1 Request JSON Body Structure
```json
{
  "query": "protein bar",
  "pageNumber": 0,
  "mode": "TYPED",
  "intentId": "0414ca3a-0088-4fc5-87e3-6d35c16b2138",
  "userSessionId": "3940927a-5a04-4ea3-b875-0439df1e7720"
}
```

#### Field Explanations:
- `query` (string): Search keywords (e.g. `"protein bar"`, `"peanut butter"`).
- `pageNumber` (integer): **0-indexed** page integer (`0` for Page 1, `1` for Page 2, `2` for Page 3, etc.).
- `mode` (string): Query submission mode (`"TYPED"`, `"AUTOSUGGEST"`, or `"RECENT_SEARCH"`).
- `intentId` (UUID string): Unique client-side intent UUID generated per search session.
- `userSessionId` (UUID string): Persistent session tracking UUID.

### 2.2 Required Request Headers

| Header Name | Type / Example | Role / Purpose |
| :--- | :--- | :--- |
| `app_version` / `appversion` | `18.2.11` | Client app version required for BFF schema routing. |
| `platform` | `WEB` | Platform category. |
| `app_sub_platform` | `WEB` | Sub-platform discriminator. |
| `tenant` | `ZEPTO` | Multi-tenant platform identifier. |
| `device_id` / `deviceid` | `87afdf7f-73d7-48ba-8be8-a6a282657dbe` | Client device tracking UUID. |
| `session_id` / `sessionid` | `3940927a-5a04-4ea3-b875-0439df1e7720` | Browser session UUID. |
| `store_id` / `storeid` | `4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8` | Servicing dark-store UUID for the delivery address. |
| `store_ids` | `4e507e91-... , 843e630a-...` | Primary and fallback store IDs. |
| `store_etas` | `{"4e507e91-...": 11, ...}` | Dark-store delivery ETA routing map. |
| `store_serviceability` | `{"data": {...}, "version": "v1"}` | Multi-tier store routing priority (Primary, Secondary, Tertiary). |
| `request-signature` | Hex SHA-256 string | Client-side HMAC request integrity signature. |
| `x-csrf-secret` | Base64 string | CSRF secret generated during session handshake. |
| `x-xsrf-token` | Token string | XSRF protection token. |
| `auth_from_cookie` | `true` | Indicates session auth is cookie/header bound. |

---

## 3. Pagination & Response Schema

### 3.1 Top-Level Response Fields
```json
{
  "layout": [ ... ],
  "pageProductCount": 30,
  "totalProductCount": 370,
  "currentPage": 0,
  "hasReachedEnd": false,
  "nextPageParams": {
    "filterMode": 1,
    "pageNumber": 1
  }
}
```

#### Pagination Fields:
- `totalProductCount` (integer): Total available products for the keyword in this dark store (e.g. 370).
- `pageProductCount` (integer): Number of products returned in the current page layout (typically 30).
- `currentPage` (integer): 0-indexed page number matching the request.
- `hasReachedEnd` (boolean): `false` if subsequent pages exist; `true` when the final page is reached.
- `nextPageParams` (object or null): When `hasReachedEnd` is `false`, contains parameters for the next page (`{"filterMode": 1, "pageNumber": currentPage + 1}`). When `hasReachedEnd` is `true`, `nextPageParams` is `null`.

### 3.2 Layout & Widget Structure
The search results page is returned as a dynamic widget array in `layout`:
- `widgetId`: Identifies the component type:
  - `"PRODUCT_GRID"`: Main search results grid containing product cards.
  - `"PREMIUM_CONTEXTUAL_ADS_V2"`: Sponsored ad banners and sponsored hero product carousels.
  - `"TITLE_WIDGET"` / `"TOP_FILTERS_WIDGET"`: Header title and category pill filters.
  - `"HORIZONTAL_LIST"`: Recommendation carousels.
- `data.resolver.data.items`: The array of items within each widget.

### 3.3 Product Card Schema (`productResponse`)
Within `PRODUCT_GRID` items, each product record is accessed via `item["productResponse"]`:

```json
{
  "id": "02d30579-dfb1-4b3f-8926-a1187c4cb0ac",
  "storeId": "4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8",
  "product": {
    "name": "RiteBite Max Protein 10g Protein Bar Choco Almond",
    "brand": "Max Protein",
    "id": "851a0781-d974-4e2d-816c-8aaaec1332ac"
  },
  "productVariant": {
    "formattedPacksize": "1 pc (50 g)",
    "quantity": 176,
    "mrp": 8000
  },
  "discountedSellingPrice": 7700,
  "mrp": 8000,
  "outOfStock": false,
  "availableQuantity": 176,
  "productCardTags": {
    "slot2": [
      {
        "tagType": "SPONSORED",
        "tagName": "Sponsored",
        "position": "P3"
      }
    ]
  },
  "cachedReRankingParams": {
    "IsOrganicBucket": false,
    "OrganicScore": 0
  }
}
```

#### Field Extraction Mapping:
1. **`store_id`**: Real Zepto store UUID from `productResponse["storeId"]` (e.g. `4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8`).
2. **`product`**: Product title from `productResponse["product"]["name"]`.
3. **`brand`**: Brand name from `productResponse["product"]["brand"]`.
4. **`price`**: Effective selling price in rupees: `productResponse["discountedSellingPrice"] / 100.0`.
5. **`mrp`**: Maximum retail price in rupees: `productResponse["mrp"] / 100.0`.
6. **`in_stock`**: `"no"` if `productResponse["outOfStock"] == True`, else `"yes"`.
7. **`units_available`**: `productResponse.get("availableQuantity")` or `productResponse.get("productVariant", {}).get("quantity")`. Left blank if null.
8. **`sponsored`**: Evaluated as `"yes"` if:
   - `productResponse.get("cachedReRankingParams", {}).get("IsOrganicBucket") == False`, OR
   - Any tag in `productResponse.get("productCardTags", {})` has `tagType == "SPONSORED"`, OR
   - The product originated from widget `PREMIUM_CONTEXTUAL_ADS_V2`.
   Otherwise `"no"`.

---

## 4. Bot Protection & CloudFront WAF Behavior

When calling `bff-gateway.zepto.com` directly via standard Python HTTP clients (`httpx`, `urllib`, `requests`):
- **Response**: `HTTP 202 Accepted`
- **Header**: `x-amzn-waf-action: challenge`
- **Reason**: AWS WAF inspects TLS fingerprints (JA3/JA4), HTTP/2 frame parameters, and requires interactive JavaScript challenge execution.
- **Handling**: Per safety and prompt guidelines, the crawler **never** attempts to bypass or automate CAPTCHA / WAF challenges. When an HTTP 202 or WAF challenge header is encountered, the crawler halts immediately and raises `BotCheckError`, falling back to ingesting authorized DevTools session recordings (`.har`) captured by the user in an authenticated Chrome browser.
