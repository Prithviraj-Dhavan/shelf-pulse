"""Script to probe live Zepto endpoints with full session headers & cookies."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os
import json
import httpx
from part1_zepto.crawler import ZeptoCrawler, LOCALITIES

def probe_live():
    crawler = ZeptoCrawler()
    
    # Read any extra cookies from environment
    waf_token = os.environ.get("AWS_WAF_TOKEN")
    cookie_str = os.environ.get("ZEPTO_COOKIES", "")
    if waf_token and "aws-waf-token" not in cookie_str:
        cookie_str = f"aws-waf-token={waf_token}; " + cookie_str

    print("=== PROBING LIVE ZEPTO BFF ENDPOINT ===")
    print(f"Target URL: {crawler.base_url}")
    print(f"User Session ID: {crawler.session_id}")
    print(f"Cookie string provided: {'YES (len=' + str(len(cookie_str)) + ')' if cookie_str else 'NO'}")

    for loc in LOCALITIES:
        locality = loc["locality"]
        headers = crawler.build_headers(loc)
        if cookie_str:
            headers["cookie"] = cookie_str

        payload = {
            "query": "protein bar",
            "pageNumber": 0,
            "mode": "TYPED",
            "intentId": "probe-live-status",
            "userSessionId": crawler.session_id
        }

        print(f"\n--- Testing Locality: {locality} ---")
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.post(crawler.base_url, json=payload, headers=headers)
                print(f"HTTP Status: {resp.status_code}")
                print(f"Response Headers:")
                for k in ["x-amzn-waf-action", "content-type", "server", "date", "x-cache", "via"]:
                    if k in resp.headers:
                        print(f"  {k}: {resp.headers.get(k)}")
                print(f"Body snippet (first 180 chars): {resp.text[:180]}")
        except Exception as e:
            print(f"Request error: {e}")

if __name__ == "__main__":
    probe_live()
