"""Empirical probe script for QuickShelf mock platform.
Probes all endpoints and chaos modes, collecting concrete measurements for docs/probe_findings.md.
"""
import httpx
import time
import json
from collections import defaultdict

BASE_URL = "http://127.0.0.1:8765"

def probe_all():
    findings = {}
    client = httpx.Client(base_url=BASE_URL, timeout=20.0)

    # 1. Health & Discovery
    health = client.get("/health").json()
    stores_resp = client.get("/v1/stores").json()
    keywords_resp = client.get("/v1/keywords").json()
    
    stores = stores_resp.get("stores", [])
    keywords = keywords_resp.get("keywords", [])
    
    findings["stores_discovered"] = stores
    findings["keywords_discovered"] = keywords

    # 2. Rate Limit Probing (Burst test)
    rate_limit_events = []
    start_t = time.time()
    for i in range(25):
        r = client.get("/v1/stores")
        if r.status_code == 429:
            rate_limit_events.append({
                "request_num": i + 1,
                "status_code": r.status_code,
                "retry_after": r.headers.get("Retry-After"),
                "body": r.json()
            })
    findings["rate_limit_probe"] = {
        "burst_requests": 25,
        "429_count": len(rate_limit_events),
        "sample_429": rate_limit_events[:3] if rate_limit_events else None
    }
    # Allow bucket to refill
    time.sleep(3.0)

    # 3. Empirically probe searches across stores, keywords, and days
    # We test a sample of combinations to capture 500, 502, soft empty, identity mismatch, and latency
    sample_days = ["2026-11-01", "2026-11-05", "2026-11-10", "2026-11-14"]
    sample_kws = [k["keyword"] for k in keywords[:4]]
    sample_stores = [s["store_id"] for s in stores]

    status_counts = defaultdict(int)
    soft_empties = []
    legitimate_empties = []
    upstream_502s = []
    server_500s = []
    identity_mismatches = []
    latencies_per_store = defaultdict(list)
    page_counts = []
    serp_fingerprints = defaultdict(list)

    print(f"Probing {len(sample_stores)} stores x {len(sample_kws)} kws across {len(sample_days)} days...")
    
    for day in sample_days:
        for kw in sample_kws:
            for store_id in sample_stores:
                for page in (1, 2, 3):
                    # rate limit friendly delay
                    time.sleep(0.12)
                    t0 = time.time()
                    try:
                        r = client.get("/v1/search", params={"store": store_id, "keyword": kw, "day": day, "page": page})
                        dt = time.time() - t0
                        latencies_per_store[store_id].append(dt)
                        status_counts[r.status_code] += 1

                        if r.status_code == 429:
                            ra = float(r.headers.get("Retry-After", "1"))
                            time.sleep(ra + 0.5)
                            continue

                        if r.status_code == 500:
                            server_500s.append({"store": store_id, "kw": kw, "day": day, "page": page})
                            continue

                        if r.status_code == 502:
                            upstream_502s.append({"store": store_id, "kw": kw, "day": day, "page": page, "error": r.json()})
                            continue

                        if r.status_code == 200:
                            data = r.json()
                            results = data.get("results", [])
                            # Check silent failure vs legitimate empty
                            if "total" not in data:
                                soft_empties.append({
                                    "store": store_id, "kw": kw, "day": day, "page": page,
                                    "has_next": data.get("has_next"),
                                    "keys": list(data.keys())
                                })
                            elif data.get("total") == 0:
                                legitimate_empties.append({"store": store_id, "kw": kw, "day": day})

                            # Check identity mismatch
                            echo_store = data.get("store_id")
                            if echo_store and echo_store != store_id:
                                identity_mismatches.append({
                                    "requested_store": store_id,
                                    "returned_store": echo_store,
                                    "day": day, "kw": kw, "page": page
                                })

                            # Check page contiguity & structure
                            if results and page == 1:
                                # Track fingerprint of page 1 products for duplicate store detection
                                fp = tuple(item["product_id"] for item in results)
                                serp_fingerprints[(kw, day)].append((store_id, fp))
                            
                            if not data.get("has_next"):
                                break
                    except Exception as exc:
                        status_counts[f"exception_{type(exc).__name__}"] += 1

    # 4. Analyze latencies to find slow store
    slow_store_analysis = {}
    for sid, lats in latencies_per_store.items():
        avg_lat = sum(lats) / len(lats) if lats else 0
        max_lat = max(lats) if lats else 0
        slow_store_analysis[sid] = {
            "avg_latency_s": round(avg_lat, 3),
            "max_latency_s": round(max_lat, 3),
            "stalls_over_5s": sum(1 for t in lats if t > 5.0),
            "sample_size": len(lats)
        }

    # 5. Analyze duplicate stores (same lat/lng + identical SERP fingerprints)
    store_map = {s["store_id"]: s for s in stores}
    duplicate_store_candidates = []
    for i in range(len(stores)):
        for j in range(i + 1, len(stores)):
            s1, s2 = stores[i], stores[j]
            if s1["lat"] == s2["lat"] and s1["lng"] == s2["lng"]:
                duplicate_store_candidates.append((s1["store_id"], s2["store_id"], s1["name"], s2["name"]))

    duplicate_evidence = []
    for s1_id, s2_id, n1, n2 in duplicate_store_candidates:
        match_count = 0
        total_compared = 0
        for (kw, day), entries in serp_fingerprints.items():
            fps = {sid: fp for sid, fp in entries}
            if s1_id in fps and s2_id in fps:
                total_compared += 1
                if fps[s1_id] == fps[s2_id]:
                    match_count += 1
        duplicate_evidence.append({
            "store_pair": (s1_id, s2_id),
            "names": (n1, n2),
            "total_queries_compared": total_compared,
            "identical_serps": match_count,
            "is_duplicate": match_count == total_compared and total_compared > 0
        })

    findings["status_counts"] = dict(status_counts)
    findings["soft_empties_count"] = len(soft_empties)
    findings["sample_soft_empty"] = soft_empties[:2] if soft_empties else None
    findings["upstream_502_count"] = len(upstream_502s)
    findings["sample_502"] = upstream_502s[:2] if upstream_502s else None
    findings["server_500_count"] = len(server_500s)
    findings["identity_mismatches_count"] = len(identity_mismatches)
    findings["sample_identity_mismatch"] = identity_mismatches[:2] if identity_mismatches else None
    findings["slow_store_analysis"] = slow_store_analysis
    findings["duplicate_store_evidence"] = duplicate_evidence

    return findings

if __name__ == "__main__":
    findings = probe_all()
    print("\n--- PROBE SUMMARY ---")
    print("Status counts:", findings["status_counts"])
    print("Soft empties:", findings["soft_empties_count"])
    print("502 errors:", findings["upstream_502_count"])
    print("500 errors:", findings["server_500_count"])
    print("Identity mismatches:", findings["identity_mismatches_count"])
    print("Duplicate store evidence:", findings["duplicate_store_evidence"])
    for sid, stat in findings["slow_store_analysis"].items():
        if stat["stalls_over_5s"] > 0:
            print(f"Slow store identified: {sid} (stalls > 5s: {stat['stalls_over_5s']}, max: {stat['max_latency_s']}s)")
    
    with open("probe_raw.json", "w") as f:
        json.dump(findings, f, indent=2)
    print("\nSaved raw findings to probe_raw.json")
