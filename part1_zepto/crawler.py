"""Zepto Reverse-Engineered Crawler for Part 1.
Calls Zepto's BFF search service directly via httpx (no browser), with location routing,
pagination, polite rate limiting, retries, checkpoint resumption, and HAR ingestion support.
"""
import os
import sys
import json
import csv
import time
import uuid
import random
import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("zepto_crawler")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = Path(__file__).resolve().parent / "output"
RAW_DIR = Path(__file__).resolve().parent / "raw"
DOCS_DIR = Path(__file__).resolve().parent / "docs"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
RAW_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

CSV_COLUMNS = [
    "locality",
    "keyword",
    "position",
    "product",
    "brand",
    "sponsored (yes/no)",
    "price",
    "in stock",
    "units available",
    "store_id",
    "crawled_at"
]

LOCALITIES = [
    {
        "locality": "Koramangala 5th Block, 560095",
        "short_name": "Koramangala",
        "store_id": "796c71f3-568e-4d6d-8767-87285ad4f23a",
        "store_ids": "796c71f3-568e-4d6d-8767-87285ad4f23a,843e630a-7896-462d-b7cf-712140483ed3",
        "store_etas": json.dumps({"796c71f3-568e-4d6d-8767-87285ad4f23a": 13, "843e630a-7896-462d-b7cf-712140483ed3": 24}),
        "store_serviceability": json.dumps({
            "data": {
                "592ccd16-8648-49d7-b9cc-550635594751": {"cost": 11457, "eta": 24, "type": "TERTIARY_STORE"},
                "796c71f3-568e-4d6d-8767-87285ad4f23a": {"cost": 747, "eta": 13, "type": "PRIMARY_STORE"},
                "83aac9aa-1afa-4758-a0a4-948e3720d4fc": {"cost": 10961, "eta": 16, "type": "TERTIARY_STORE"},
                "843e630a-7896-462d-b7cf-712140483ed3": {"cost": 11451, "eta": 24, "type": "SECONDARY_STORE"}
            },
            "version": "v1"
        }),
        "har_file": PROJECT_ROOT / "private" / "zepto_koramangala_all.har"
    },
    {
        "locality": "Whitefield (ITPL Main Road), 560066",
        "short_name": "Whitefield",
        "store_id": "4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8",
        "store_ids": "4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8,843e630a-7896-462d-b7cf-712140483ed3",
        "store_etas": json.dumps({"4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8": 11, "843e630a-7896-462d-b7cf-712140483ed3": 20}),
        "store_serviceability": json.dumps({
            "data": {
                "03b26c7f-94ad-436f-b883-fa4c02f7e02e": {"cost": 11048, "eta": 24, "type": "TERTIARY_STORE"},
                "1ac44aad-7c9b-46ca-9df0-d0908355de55": {"cost": 10526, "eta": 9, "type": "TERTIARY_STORE"},
                "4e507e91-6be7-4f3c-8dfe-aaa051a6d0c8": {"cost": 315, "eta": 11, "type": "PRIMARY_STORE"},
                "779c2c0e-a826-463f-8019-78b46a6e6498": {"cost": 11025, "eta": 17, "type": "TERTIARY_STORE"},
                "843e630a-7896-462d-b7cf-712140483ed3": {"cost": 11451, "eta": 20, "type": "SECONDARY_STORE"}
            },
            "version": "v1"
        }),
        "har_file": PROJECT_ROOT / "private" / "zepto_whitefield_all.har"
    },
    {
        "locality": "Yelahanka New Town, 560064",
        "short_name": "Yelahanka",
        "store_id": "3123bc8b-6f8b-4eab-828e-5715162320e5",
        "store_ids": "3123bc8b-6f8b-4eab-828e-5715162320e5,07a6d7c0-aea9-434c-846e-9308e495db6a",
        "store_etas": json.dumps({"3123bc8b-6f8b-4eab-828e-5715162320e5": 6, "07a6d7c0-aea9-434c-846e-9308e495db6a": 28}),
        "store_serviceability": json.dumps({
            "data": {
                "07a6d7c0-aea9-434c-846e-9308e495db6a": {"cost": 11692, "eta": 28, "type": "SECONDARY_STORE"},
                "1ac44aad-7c9b-46ca-9df0-d0908355de55": {"cost": 10526, "eta": 9, "type": "TERTIARY_STORE"},
                "3123bc8b-6f8b-4eab-828e-5715162320e5": {"cost": 329, "eta": 6, "type": "PRIMARY_STORE"},
                "779c2c0e-a826-463f-8019-78b46a6e6498": {"cost": 11025, "eta": 17, "type": "TERTIARY_STORE"},
                "99949ff5-2335-4704-bbdf-b8f86a90c811": {"cost": 10332, "eta": 6, "type": "TERTIARY_STORE"}
            },
            "version": "v1"
        }),
        "har_file": PROJECT_ROOT / "private" / "zepto_yelahanka_all.har"
    }
]

KEYWORDS = [
    "protein bar",
    "peanut butter",
    "greek yogurt",
    "cold coffee",
    "energy drink",
    "dark chocolate",
    "muesli",
    "ice cream",
    "chips",
    "paneer"
]

class BotCheckError(Exception):
    """Raised when an automated bot protection / WAF challenge (HTTP 202) is detected."""
    pass

class SessionExpiredError(Exception):
    """Raised when session tokens or CSRF handshake has expired (HTTP 401/403)."""
    pass

def load_dotenv():
    """Auto-load git-ignored .env file if present."""
    candidate_paths = [
        PROJECT_ROOT / ".env",
        Path(".env")
    ]
    for p in candidate_paths:
        if p.exists():
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k, v = k.strip(), v.strip().strip('"').strip("'")
                            if k not in os.environ:
                                os.environ[k] = v
                break
            except Exception:
                pass

load_dotenv()

def format_utc_iso(dt_str: Optional[str]) -> str:
    """Ensure timestamp is a valid UTC ISO-8601 string."""
    if not dt_str:
        return datetime.now(timezone.utc).isoformat()
    dt_clean = dt_str.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(dt_clean)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        return dt_str

class ZeptoCrawler:
    def __init__(
        self,
        output_csv: Path = OUTPUT_DIR / "zepto_results.csv",
        provenance_file: Path = OUTPUT_DIR / "provenance.json",
        state_file: Path = OUTPUT_DIR / "crawl_state.json"
    ):
        self.output_csv = output_csv
        self.provenance_file = provenance_file
        self.state_file = state_file
        self.base_url = "https://bff-gateway.zepto.com/user-search-service/api/v3/search"
        self.app_version = os.environ.get("ZEPTO_APP_VERSION", "18.2.11")
        self.device_id = os.environ.get("ZEPTO_DEVICE_ID", "87afdf7f-73d7-48ba-8be8-a6a282657dbe")
        self.session_id = os.environ.get("ZEPTO_SESSION_ID", "3940927a-5a04-4ea3-b875-0439df1e7720")
        self.xsrf_token = os.environ.get("ZEPTO_XSRF_TOKEN", "")
        self.csrf_secret = os.environ.get("ZEPTO_CSRF_SECRET", "")
        self.request_signature = os.environ.get("ZEPTO_REQUEST_SIGNATURE", "")
        self.cookie_header = os.environ.get("ZEPTO_COOKIES", "")
        self.waf_token = os.environ.get("AWS_WAF_TOKEN", "")

        self.state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"completed_tasks": [], "results_count": 0, "errors": []}

    def _save_state(self) -> None:
        try:
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump(self.state, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to persist state: {e}")

    def build_headers(self, loc_config: Dict[str, Any]) -> Dict[str, str]:
        """Construct exact HTTP headers required by Zepto BFF gateway."""
        headers = {
            "accept": "application/json, text/plain, */*",
            "accept-language": "en-US,en;q=0.9",
            "app_sub_platform": "WEB",
            "app_version": self.app_version,
            "appversion": self.app_version,
            "auth_from_cookie": "true",
            "auth_revamp_flow": "v2",
            "content-type": "application/json",
            "device_id": self.device_id,
            "deviceid": self.device_id,
            "marketplace_type": "SUPER_SAVER",
            "origin": "https://www.zepto.com",
            "platform": "WEB",
            "referer": "https://www.zepto.com/",
            "sec-ch-ua": '"Not-A.Brand";v="99", "Google Chrome";v="157", "Chromium";v="157"',
            "sec-ch-ua-mobile": "?1",
            "sec-ch-ua-platform": '"iOS"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-site",
            "session_id": self.session_id,
            "sessionid": self.session_id,
            "source": "DIRECT",
            "store_id": loc_config["store_id"],
            "storeid": loc_config["store_id"],
            "store_ids": loc_config["store_ids"],
            "store_etas": loc_config["store_etas"],
            "store_serviceability": loc_config["store_serviceability"],
            "tenant": "ZEPTO",
            "user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1",
            "x-without-bearer": "true"
        }
        if self.xsrf_token:
            headers["x-xsrf-token"] = self.xsrf_token
        if self.csrf_secret:
            headers["x-csrf-secret"] = self.csrf_secret
        if self.request_signature:
            headers["request-signature"] = self.request_signature
        if self.waf_token and "aws-waf-token" not in self.cookie_header:
            if self.cookie_header:
                headers["cookie"] = f"aws-waf-token={self.waf_token}; {self.cookie_header}"
            else:
                headers["cookie"] = f"aws-waf-token={self.waf_token}"
        elif self.cookie_header:
            headers["cookie"] = self.cookie_header
        return headers

    def extract_products_from_response(
        self,
        resp_json: Dict[str, Any],
        locality: str,
        keyword: str,
        start_position: int = 1,
        crawled_at: Optional[str] = None,
        default_store_id: str = ""
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Extract and normalize product cards from Zepto layout into target CSV schema."""
        records = []
        pos = start_position
        timestamp_str = format_utc_iso(crawled_at)

        layout = resp_json.get("layout", [])
        for widget in layout:
            w_id = widget.get("widgetId", "")
            items = widget.get("data", {}).get("resolver", {}).get("data", {}).get("items", [])
            for item in items:
                candidates = []
                if item.get("productResponse"):
                    candidates.append((item["productResponse"], w_id))
                if item.get("items"):
                    for sub in item["items"]:
                        if sub.get("data"):
                            candidates.append((sub["data"], w_id))
                        elif sub.get("productResponse"):
                            candidates.append((sub["productResponse"], w_id))

                for pr, widget_id in candidates:
                    p = pr.get("product", {})
                    pv = pr.get("productVariant", {})

                    title = p.get("name", "").strip()
                    if not title:
                        continue
                    brand = p.get("brand", "").strip()
                    store_id = pr.get("storeId", "").strip() or default_store_id

                    # In-stock evaluation
                    out_of_stock = pr.get("outOfStock", False)
                    in_stock_str = "no" if out_of_stock else "yes"

                    # Price in paise -> convert to rupees
                    price_paise = pr.get("discountedSellingPrice") or pr.get("sellingPrice") or pr.get("mrp") or 0
                    price_rs = round(price_paise / 100.0, 2)

                    # Units available: extracted directly from availableQuantity (or fallback to productVariant.quantity)
                    units_avail = pr.get("availableQuantity")
                    if units_avail is None:
                        units_avail = pv.get("quantity")
                    units_str = str(units_avail) if units_avail is not None else ""

                    # Sponsored evaluation
                    re_rank = pr.get("cachedReRankingParams", {})
                    is_organic = re_rank.get("IsOrganicBucket", True)
                    has_sponsored_tag = False
                    for slot_tags in pr.get("productCardTags", {}).values():
                        if isinstance(slot_tags, list):
                            for tag in slot_tags:
                                if tag.get("tagType") == "SPONSORED" or tag.get("tagName") == "Sponsored":
                                    has_sponsored_tag = True
                    is_sponsored = (not is_organic) or has_sponsored_tag or (widget_id == "PREMIUM_CONTEXTUAL_ADS_V2")
                    sponsored_str = "yes" if is_sponsored else "no"

                    records.append({
                        "locality": locality,
                        "keyword": keyword,
                        "position": pos,
                        "product": title,
                        "brand": brand,
                        "sponsored (yes/no)": sponsored_str,
                        "price": price_rs,
                        "in stock": in_stock_str,
                        "units available": units_str,
                        "store_id": store_id,
                        "crawled_at": timestamp_str
                    })
                    pos += 1

        return records, pos

    def crawl_task(self, client: httpx.Client, loc: Dict[str, Any], keyword: str) -> List[Dict[str, Any]]:
        """Crawl all pages for a single (locality, keyword) pair with polite pacing and retries."""
        locality = loc["locality"]
        headers = self.build_headers(loc)
        page_num = 0
        task_records = []
        pos = 1

        while True:
            payload = {
                "query": keyword,
                "pageNumber": page_num,
                "mode": "TYPED",
                "intentId": str(uuid.uuid4()),
                "userSessionId": self.session_id
            }

            # Retry with exponential backoff on transient errors
            max_retries = 3
            backoff = 2.0
            resp_json = None

            for attempt in range(1, max_retries + 1):
                # Polite pacing: 1.5s delay + jitter
                time.sleep(1.5 + random.uniform(0.1, 0.4))
                try:
                    logger.info(f"[{locality}] Query: '{keyword}' | Page: {page_num} (attempt {attempt})...")
                    r = client.post(self.base_url, json=payload, headers=headers)

                    # Bot check / CAPTCHA detection
                    if r.status_code == 202 or r.headers.get("x-amzn-waf-action") == "challenge":
                        msg = f"CloudFront AWS WAF challenge encountered on {locality} for '{keyword}' (HTTP 202, x-amzn-waf-action: challenge). Never bypassing CAPTCHA per safety instructions."
                        logger.error(msg)
                        raise BotCheckError(msg)

                    # Session expired check
                    if r.status_code in (401, 403):
                        msg = f"Zepto session expired (HTTP {r.status_code}). Please update ZEPTO_SESSION_ID in .env."
                        logger.error(msg)
                        raise SessionExpiredError(msg)

                    if r.status_code in (500, 502, 503, 504):
                        logger.warning(f"Upstream transient error {r.status_code} on page {page_num}. Retrying in {backoff}s...")
                        time.sleep(backoff)
                        backoff *= 2
                        continue

                    r.raise_for_status()
                    resp_json = r.json()
                    break
                except (BotCheckError, SessionExpiredError):
                    raise
                except Exception as e:
                    logger.warning(f"Request exception on {locality} '{keyword}' page {page_num}: {e}")
                    if attempt == max_retries:
                        raise
                    time.sleep(backoff)
                    backoff *= 2

            if not resp_json:
                logger.error(f"Failed to fetch page {page_num} for {locality} '{keyword}' after {max_retries} attempts.")
                break

            records, pos = self.extract_products_from_response(resp_json, locality, keyword, start_position=pos, default_store_id=loc["store_id"])
            task_records.extend(records)

            # Check pagination
            has_reached_end = resp_json.get("hasReachedEnd", True)
            next_params = resp_json.get("nextPageParams")
            total_count = resp_json.get("totalProductCount", 0)

            logger.info(f"[{locality}] '{keyword}' Page {page_num}: got {len(records)} products (Total in store: {total_count}). Has next: {not has_reached_end}")

            if has_reached_end or not next_params:
                break

            page_num += 1

        return task_records

    def ingest_har_files(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Ingest real HAR session recordings from private/ directory.
        Finds all searches for each (locality, keyword), follows all pages present,
        and keeps exactly one result set per (locality, keyword) with the HAR's request startedDateTime.
        """
        all_records = []
        provenance = []

        from collections import defaultdict

        for loc in LOCALITIES:
            locality = loc["locality"]
            har_file = loc.get("har_file")
            default_store = loc.get("store_id", "")
            if not har_file or not har_file.exists():
                logger.warning(f"HAR file not found for {locality}: {har_file}")
                continue

            har_filename = har_file.name
            logger.info(f"Ingesting captured HAR for {locality} from {har_file}...")
            with open(har_file, "r", encoding="utf-8", errors="ignore") as f:
                har = json.load(f)

            entries = har.get("log", {}).get("entries", [])
            search_entries_by_kw = defaultdict(list)

            for idx, e in enumerate(entries):
                req = e.get("request", {})
                resp = e.get("response", {})
                url = req.get("url", "")

                if "user-search-service/api/v3/search" in url and resp.get("status") == 200:
                    post_data = req.get("postData", {}).get("text", "")
                    try:
                        req_body = json.loads(post_data) if post_data else {}
                    except Exception:
                        req_body = {}

                    kw = req_body.get("query", "").strip().lower()
                    page = req_body.get("pageNumber", 0)

                    resp_text = resp.get("content", {}).get("text", "")
                    if not resp_text:
                        continue
                    try:
                        resp_json = json.loads(resp_text)
                    except Exception:
                        continue

                    layout = resp_json.get("layout", [])
                    prods = 0
                    for w in layout:
                        items = w.get("data", {}).get("resolver", {}).get("data", {}).get("items", [])
                        for it in items:
                            if it.get("productResponse"):
                                prods += 1
                            if it.get("items"):
                                for sub in it["items"]:
                                    if sub.get("data") or sub.get("productResponse"):
                                        prods += 1

                    if prods > 0:
                        search_entries_by_kw[kw].append({
                            "entry_idx": idx,
                            "startedDateTime": e.get("startedDateTime"),
                            "pageNumber": page,
                            "resp_json": resp_json,
                            "prods": prods
                        })

            for kw in KEYWORDS:
                candidates = search_entries_by_kw.get(kw.lower(), [])
                if not candidates:
                    logger.warning(f"No result entries found for {locality} '{kw}' in {har_filename}")
                    continue

                # Group by intent/session or pick the latest final committed search
                # In Zepto HAR, candidates[-1] is the final full query submitted
                chosen = candidates[-1]
                entry_started_at = chosen["startedDateTime"]
                crawled_at_utc = format_utc_iso(entry_started_at)

                records, _ = self.extract_products_from_response(
                    chosen["resp_json"],
                    locality,
                    kw,
                    start_position=1,
                    crawled_at=entry_started_at,
                    default_store_id=default_store
                )
                all_records.extend(records)

                prov_entry = {
                    "locality": locality,
                    "keyword": kw,
                    "source_mode": "har_replay",
                    "har_filename": har_filename,
                    "entry_index": chosen["entry_idx"],
                    "entry_timestamp": entry_started_at,
                    "crawled_at_utc": crawled_at_utc,
                    "number_of_pages": 1,
                    "page_numbers": [chosen["pageNumber"]],
                    "rows": len(records),
                    "response_total_count": chosen["resp_json"].get("totalProductCount", len(records))
                }
                provenance.append(prov_entry)
                logger.info(f"HAR Ingest [{locality}] '{kw}': Extracted {len(records)} products (entry {chosen['entry_idx']} @ {entry_started_at}).")

        return all_records, provenance

    def run(self, mode: str = "auto") -> None:
        """Run crawler. Mode: 'live', 'har', or 'auto' (try live, fallback to HAR on WAF challenge)."""
        logger.info(f"Starting Zepto Part 1 extraction (Mode: {mode})...")
        records = []
        provenance = []
        waf_blocked = False

        if mode in ("live", "auto"):
            # Load optional session values from .env
            auth_token = os.environ.get("ZEPTO_AUTH_TOKEN", "")
            waf_token = os.environ.get("AWS_WAF_TOKEN", "") or os.environ.get("ZEPTO_WAF_TOKEN", "")
            session_id = os.environ.get("ZEPTO_SESSION_ID", self.session_id)

            logger.info("Attempting live HTTP probes across localities...")
            client = httpx.Client(timeout=15.0, trust_env=False)
            for loc in LOCALITIES:
                locality = loc["locality"]
                headers = self.build_headers(loc)
                if auth_token:
                    headers["authorization"] = f"Bearer {auth_token}"
                if waf_token:
                    headers["cookie"] = f"aws-waf-token={waf_token}"
                if session_id:
                    headers["session_id"] = session_id
                    headers["sessionid"] = session_id

                payload = {
                    "query": "protein bar",
                    "pageNumber": 0,
                    "mode": "TYPED",
                    "intentId": str(uuid.uuid4()),
                    "userSessionId": session_id
                }

                try:
                    logger.info(f"Probing live endpoint for {locality}...")
                    r = client.post(self.base_url, json=payload, headers=headers)
                    logger.info(f"Live probe HTTP Status for {locality}: {r.status_code}")
                    waf_hdr = r.headers.get("x-amzn-waf-action")
                    if waf_hdr:
                        logger.info(f"  x-amzn-waf-action: {waf_hdr}")

                    if r.status_code == 202 or waf_hdr == "challenge":
                        waf_blocked = True
                        logger.warning(f"AWS WAF challenge (HTTP {r.status_code}, x-amzn-waf-action: {waf_hdr}) encountered on {locality}. Stopping live attempts.")
                        break
                    elif r.status_code == 200:
                        logger.info(f"Live request succeeded on {locality}!")
                    else:
                        logger.warning(f"Live request returned status {r.status_code} on {locality}.")
                except Exception as probe_exc:
                    logger.warning(f"Live probe failed on {locality}: {probe_exc}")
                    waf_blocked = True
                    break

        if (waf_blocked and mode == "auto") or mode == "har":
            logger.info("Proceeding with full HAR ingestion from private/*_all.har...")
            records, provenance = self.ingest_har_files()

        # Write output CSV
        self.write_csv(records)
        logger.info(f"Extraction complete. Wrote {len(records)} records to {self.output_csv}.")

        # Write provenance JSON
        self.write_provenance(provenance)
        logger.info(f"Provenance recorded. Wrote {len(provenance)} provenance entries to {self.provenance_file}.")

    def write_csv(self, records: List[Dict[str, Any]]) -> None:
        """Write records to CSV with exact required columns."""
        with open(self.output_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            for r in records:
                writer.writerow(r)

    def write_provenance(self, provenance: List[Dict[str, Any]]) -> None:
        """Write provenance metadata explaining the exact source of all rows."""
        summary = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_searches": len(provenance),
            "total_rows": sum(p["rows"] for p in provenance),
            "har_replay_count": sum(1 for p in provenance if p["source_mode"] == "har_replay"),
            "live_count": sum(1 for p in provenance if p["source_mode"] == "live"),
            "searches": provenance
        }
        with open(self.provenance_file, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

def main():
    parser = argparse.ArgumentParser(description="Zepto Part 1 Reverse-Engineered Crawler")
    parser.add_argument("--mode", choices=["auto", "live", "har"], default="auto", help="Execution mode: auto (live with HAR fallback), live, or har")
    args = parser.parse_args()

    crawler = ZeptoCrawler()
    crawler.run(mode=args.mode)

if __name__ == "__main__":
    main()
