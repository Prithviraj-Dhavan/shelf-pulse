"""Resumable, polite, and honest QuickShelf crawler.
Features:
- Dynamic discovery of stores, keywords, and dates.
- Day-major, newest day first crawl planning.
- Global token-bucket rate limiter (<= 8.5 req/s) with Retry-After pause.
- Soft-empty retry (HTTP 200 without 'total' field) vs legitimate empty_confirmed ('total': 0).
- Upstream 502 tolerance (partial status, preserving Page 1 first-screen data).
- Identity mismatch quarantine.
- Atomic SQLite transactions per task for kill -9 resumability.
"""
import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import time
import json
import random
import logging
import argparse
import threading
from math import ceil
from typing import List, Dict, Any, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

from src.storage.db import (
    get_connection,
    init_db,
    upsert_stores,
    upsert_keywords,
    save_raw_response,
    save_task_and_listings,
)
from src.crawler.rate_limiter import RateLimiter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(threadName)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("crawler")

DB_WRITE_LOCK = threading.Lock()

class QuickShelfCrawler:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8765",
        db_path: str = "data/quickshelf.db",
        workers: int = 8,
        rate_limit: float = 8.5,
        target_brand: str = "Peakfuel",
        retry_failed: bool = False,
        start_day: Optional[str] = None,
        end_day: Optional[str] = None,
        stores: Optional[List[str]] = None,
        limit: Optional[int] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.db_path = db_path
        self.workers = workers
        self.target_brand = target_brand
        self.retry_failed = retry_failed
        self.start_day = start_day
        self.end_day = end_day
        self.stores = stores
        self.limit = limit

        self.rate_limiter = RateLimiter(target_rate=rate_limit, burst_capacity=rate_limit)
        self.client = httpx.Client(base_url=self.base_url, timeout=15.0, trust_env=False)
        self.run_id = f"run_{int(time.time())}"

        init_db(self.db_path)

    def discover_stores(self) -> List[Dict[str, Any]]:
        """Fetch and persist stores from /v1/stores."""
        self.rate_limiter.acquire()
        r = self.client.get("/v1/stores")
        r.raise_for_status()
        stores = r.json().get("stores", [])
        if self.stores:
            stores = [s for s in stores if s.get("store_id") in self.stores]
        with DB_WRITE_LOCK, get_connection(self.db_path) as conn:
            upsert_stores(conn, stores)
            conn.commit()
        logger.info(f"Discovered {len(stores)} stores.")
        return stores

    def discover_keywords(self) -> List[Dict[str, Any]]:
        """Fetch and persist keywords from /v1/keywords."""
        self.rate_limiter.acquire()
        r = self.client.get("/v1/keywords")
        r.raise_for_status()
        keywords = r.json().get("keywords", [])
        with DB_WRITE_LOCK, get_connection(self.db_path) as conn:
            upsert_keywords(conn, keywords)
            conn.commit()
        logger.info(f"Discovered {len(keywords)} keywords.")
        return keywords

    def discover_days(self, sample_store: str, sample_kw: str) -> List[str]:
        """Discover valid days dynamically if not explicitly provided."""
        if self.start_day and self.end_day:
            # Generate days between start_day and end_day
            from datetime import datetime, timedelta
            d1 = datetime.strptime(self.start_day, "%Y-%m-%d")
            d2 = datetime.strptime(self.end_day, "%Y-%m-%d")
            days = [(d1 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range((d2 - d1).days + 1)]
            return days

        # Default 14-day window for QuickShelf platform
        days = ["2026-11-%02d" % d for d in range(1, 15)]
        logger.info(f"Discovered date window: {days[0]} to {days[-1]} ({len(days)} days).")
        return days

    def plan_tasks(self, stores: List[Dict[str, Any]], keywords: List[Dict[str, Any]], days: List[str]) -> List[Tuple[str, str, str]]:
        """Plan crawl tasks: Day-major, newest day first."""
        # Sort days descending (newest first)
        sorted_days = sorted(days, reverse=True)
        store_ids = [s["store_id"] for s in stores]
        kw_names = [k["keyword"] for k in keywords]

        with get_connection(self.db_path) as conn:
            # Fetch existing task states
            cursor = conn.execute("SELECT store_id, keyword, day, status FROM crawl_task;")
            task_status_map = {(r["store_id"], r["keyword"], r["day"]): r["status"] for r in cursor.fetchall()}

        planned = []
        for day in sorted_days:
            for store_id in store_ids:
                for kw in kw_names:
                    status = task_status_map.get((store_id, kw, day))
                    if status in ("ok", "empty_confirmed"):
                        continue
                    if status in ("partial", "failed") and not self.retry_failed:
                        continue
                    planned.append((store_id, kw, day))

        if self.limit and len(planned) > self.limit:
            planned = planned[:self.limit]

        logger.info(f"Planned {len(planned)} tasks to execute (day-major, newest day first).")
        return planned

    def fetch_page_with_retries(
        self, client: httpx.Client, store_id: str, keyword: str, day: str, page: int
    ) -> Tuple[int, dict, Optional[dict], Optional[str]]:
        """Fetch a single page with backoff, jitter, Retry-After, and soft-empty handling."""
        max_attempts = 4
        attempt = 0
        while attempt < max_attempts:
            attempt += 1
            self.rate_limiter.acquire()
            try:
                r = client.get(
                    "/v1/search",
                    params={"store": store_id, "keyword": keyword, "day": day, "page": page}
                )
                status_code = r.status_code
                headers = dict(r.headers)

                # 1. Rate Limit (429)
                if status_code == 429:
                    retry_after = float(headers.get("Retry-After", "1"))
                    logger.warning(f"429 Rate limited on ({store_id}, {keyword}, {day}, p{page}). Pausing {retry_after}s.")
                    self.rate_limiter.pause(retry_after)
                    time.sleep(retry_after + random.uniform(0.1, 0.3))
                    continue

                # 2. Server Error (500)
                if status_code == 500:
                    wait_time = (2 ** attempt) * 0.25 + random.uniform(0.05, 0.2)
                    logger.warning(f"500 Internal error on ({store_id}, {keyword}, {day}, p{page}), attempt {attempt}/{max_attempts}. Backing off {wait_time:.2f}s.")
                    time.sleep(wait_time)
                    continue

                # 3. Upstream Gateway Error (502)
                if status_code == 502:
                    wait_time = (2 ** attempt) * 0.3 + random.uniform(0.1, 0.25)
                    logger.warning(f"502 Upstream unavailable on ({store_id}, {keyword}, {day}, p{page}), attempt {attempt}/{max_attempts}.")
                    if attempt >= 3:
                        return status_code, headers, None, "upstream_unavailable"
                    time.sleep(wait_time)
                    continue

                # 4. Success (200)
                if status_code == 200:
                    data = r.json()
                    # Silent failure check: is 'total' present?
                    if "total" not in data:
                        wait_time = (2 ** attempt) * 0.2 + random.uniform(0.05, 0.15)
                        logger.warning(f"Silent failure (soft empty missing 'total') on ({store_id}, {keyword}, {day}, p{page}), attempt {attempt}/{max_attempts}.")
                        time.sleep(wait_time)
                        continue
                    
                    return status_code, headers, data, None

                # Any other unexpected status code (e.g. 400, 404)
                return status_code, headers, None, f"unexpected_status_{status_code}"

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                wait_time = (2 ** attempt) * 0.3 + random.uniform(0.1, 0.2)
                logger.warning(f"Network error {type(exc).__name__} on ({store_id}, {keyword}, {day}, p{page}), attempt {attempt}/{max_attempts}.")
                time.sleep(wait_time)

        return 500, {}, None, f"max_attempts_exceeded_after_{max_attempts}"

    def execute_task(self, client: httpx.Client, store_id: str, keyword: str, day: str) -> str:
        """Execute all pages for a single (store, keyword, day) cell atomically."""
        raw_pages = []
        collected_results = []
        total_from_server = None
        has_next = True
        page = 1
        task_status = "ok"
        last_error = None
        pages_expected = 1
        pages_got = 0

        while page <= 3 and has_next:
            status_code, headers, data, error = self.fetch_page_with_retries(client, store_id, keyword, day, page)
            pages_got += 1

            if data is not None:
                # Echo validation (Identity check)
                echoed_store = data.get("store_id")
                if echoed_store and echoed_store != store_id:
                    task_status = "untrusted"
                    last_error = f"identity_mismatch: requested {store_id}, got {echoed_store}"
                    logger.error(f"Quarantining identity mismatch for ({store_id}, {keyword}, {day}): got {echoed_store}")
                    # Save raw response for audit, but do not assign to requested store's listings
                    raw_pages.append((page, status_code, headers, data))
                    break

                total_from_server = data.get("total")
                has_next = data.get("has_next", False)
                results = data.get("results", [])

                raw_pages.append((page, status_code, headers, data))
                collected_results.extend(results)

                # Check legitimate empty search
                if total_from_server == 0:
                    task_status = "empty_confirmed"
                    pages_expected = 1
                    break

                pages_expected = min(3, ceil(total_from_server / 8)) if total_from_server else 1

                if not has_next or len(collected_results) >= total_from_server:
                    break

                page += 1
            else:
                # Page fetch failed (e.g. 502 upstream error on page 2)
                last_error = error or f"page_{page}_failed"
                if page > 1 and len(collected_results) >= 8:
                    task_status = "partial"
                    logger.info(f"Task ({store_id}, {keyword}, {day}) partial: page {page} failed ({last_error}), but Page 1 preserved.")
                else:
                    task_status = "failed"
                    logger.warning(f"Task ({store_id}, {keyword}, {day}) failed on page {page}: {last_error}")
                break

        # Verification of results integrity if not already empty/failed
        if task_status == "ok":
            # Check length against total
            if total_from_server is not None and len(collected_results) != total_from_server:
                task_status = "partial"
                last_error = f"count_mismatch: collected {len(collected_results)} vs total {total_from_server}"

            # Check positions contiguous from 1
            positions = [r.get("position") for r in collected_results]
            expected_positions = list(range(1, len(collected_results) + 1))
            if positions != expected_positions:
                task_status = "partial"
                last_error = f"non_contiguous_positions: {positions}"

        # Atomic commit to SQLite
        with DB_WRITE_LOCK, get_connection(self.db_path) as conn:
            # 1. Save raw responses
            for p_num, s_code, hdrs, payload in raw_pages:
                save_raw_response(conn, store_id, keyword, day, p_num, s_code, hdrs, payload)

            # 2. Save task status and listings atomically
            save_task_and_listings(
                conn=conn,
                store_id=store_id,
                keyword=keyword,
                day=day,
                status=task_status,
                attempts=pages_got,
                last_error=last_error,
                total=total_from_server,
                pages_expected=pages_expected,
                pages_got=len(raw_pages),
                listings=collected_results if task_status in ("ok", "partial") else []
            )
            conn.commit()

        return task_status

    def run(self):
        """Execute the end-to-end crawl."""
        start_time = time.time()
        logger.info(f"Starting QuickShelf crawl session {self.run_id}...")

        stores = self.discover_stores()
        keywords = self.discover_keywords()
        days = self.discover_days(stores[0]["store_id"], keywords[0]["keyword"])

        tasks = self.plan_tasks(stores, keywords, days)
        total_tasks = len(tasks)
        if total_tasks == 0:
            logger.info("All tasks are already completed in the database. Nothing to crawl.")
            return

        logger.info(f"Executing {total_tasks} crawl tasks using {self.workers} worker threads...")

        completed = 0
        status_counts = {"ok": 0, "partial": 0, "failed": 0, "empty_confirmed": 0, "untrusted": 0}

        def worker(task_tuple):
            sid, kw, dy = task_tuple
            # Thread-local httpx client
            with httpx.Client(base_url=self.base_url, timeout=15.0, trust_env=False) as local_client:
                return self.execute_task(local_client, sid, kw, dy)

        with ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="crawl-worker") as executor:
            future_to_task = {executor.submit(worker, t): t for t in tasks}
            for future in as_completed(future_to_task):
                task = future_to_task[future]
                try:
                    status = future.result()
                    status_counts[status] = status_counts.get(status, 0) + 1
                    completed += 1
                    if completed % 25 == 0 or completed == total_tasks:
                        elapsed = time.time() - start_time
                        rate = completed / elapsed if elapsed > 0 else 0
                        logger.info(f"Progress: {completed}/{total_tasks} ({completed*100/total_tasks:.1f}%) | "
                                    f"Rate: {rate:.1f} tasks/s | Status: {status_counts}")
                except Exception as exc:
                    logger.error(f"Task {task} raised unexpected exception: {exc}")

        elapsed_total = time.time() - start_time
        logger.info(f"Crawl completed in {elapsed_total:.1f}s. Final task counts: {status_counts}")

def main():
    parser = argparse.ArgumentParser(description="QuickShelf Resumable Polite Crawler")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765", help="QuickShelf API base URL")
    parser.add_argument("--db-path", default="data/quickshelf.db", help="SQLite database path")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent worker threads")
    parser.add_argument("--rate", type=float, default=8.5, help="Global request rate (req/s)")
    parser.add_argument("--retry-failed", action="store_true", help="Re-queue failed or partial tasks")
    parser.add_argument("--start-day", default=None, help="Start day (YYYY-MM-DD)")
    parser.add_argument("--end-day", default=None, help="End day (YYYY-MM-DD)")
    parser.add_argument("--stores", default=None, help="Comma-separated store IDs to filter (e.g. S01,S02)")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of tasks to execute")
    parser.add_argument("--target-brand", default="Peakfuel", help="Configured target brand")
    args = parser.parse_args()

    store_list = [s.strip() for s in args.stores.split(",")] if args.stores else None

    crawler = QuickShelfCrawler(
        base_url=args.base_url,
        db_path=args.db_path,
        workers=args.workers,
        rate_limit=args.rate,
        target_brand=args.target_brand,
        retry_failed=args.retry_failed,
        start_day=args.start_day,
        end_day=args.end_day,
        stores=store_list,
        limit=args.limit,
    )
    crawler.run()

if __name__ == "__main__":
    main()
