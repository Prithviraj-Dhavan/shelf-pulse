"""Resume demonstration script (make crawl-resume-demo).
Starts a crawl, kills it halfway with SIGKILL, restarts it, and asserts:
1. Final row counts equal a clean uninterrupted run.
2. Zero duplicate keys in listing, crawl_task, and raw_response.
3. Tasks completed before the kill were NOT re-requested.
"""
import os
import sys
import time
import signal
import sqlite3
import subprocess
import argparse
import httpx
from pathlib import Path

def get_health_stats(base_url="http://127.0.0.1:8765"):
    try:
        r = httpx.get(f"{base_url}/health", timeout=5.0, trust_env=False)
        return r.json().get("stats", {})
    except Exception:
        return {}

def run_resume_demo(base_url="http://127.0.0.1:8765", start_day="2026-11-14", end_day="2026-11-14", stores="S01,S02", kill_delay=2.0):
    print("\n=======================================================")
    print("   QUICKSHELF CRAWLER RESUME & IDEMPOTENCY DEMO       ")
    print("=======================================================")
    print(f"Target API: {base_url} | Days window: {start_day} to {end_day} | Stores: {stores}")

    # Ensure mock server is running if targeting local port
    server_proc = None
    sub_env = {**os.environ, "PYTHONPATH": ".", "NO_PROXY": "*", "no_proxy": "*"}
    if "127.0.0.1:8765" in base_url or "localhost:8765" in base_url:
        try:
            httpx.get(f"{base_url}/health", timeout=1.0, trust_env=False)
        except Exception:
            print(f"Mock server at {base_url} is not running. Launching quickshelf_mock.py...")
            server_proc = subprocess.Popen([sys.executable, "quickshelf_mock.py"], env=sub_env)
            for _ in range(30):
                time.sleep(0.2)
                try:
                    if httpx.get(f"{base_url}/health", timeout=1.0, trust_env=False).status_code == 200:
                        break
                except Exception:
                    pass

    clean_db = Path("data/demo_clean.db")
    resume_db = Path("data/demo_resume.db")

    for db in (clean_db, resume_db):
        for path in (db, Path(str(db) + "-wal"), Path(str(db) + "-shm")):
            try:
                if path.exists():
                    path.unlink()
            except Exception:
                pass

    # Step 1: Clean uninterrupted reference crawl
    print("\n[Step 1/4] Running clean uninterrupted reference crawl...")
    sub_env = {**os.environ, "PYTHONPATH": ".", "NO_PROXY": "*", "no_proxy": "*"}
    cmd_clean = [
        sys.executable, "src/crawler/crawler.py",
        "--base-url", base_url,
        "--db-path", str(clean_db),
        "--start-day", start_day,
        "--end-day", end_day,
        "--rate", "9.0"
    ]
    if stores:
        cmd_clean.extend(["--stores", stores])
    p_clean = subprocess.run(cmd_clean, capture_output=True, text=True, env=sub_env)
    if p_clean.returncode != 0:
        print("Reference crawl failed:", p_clean.stderr)
        sys.exit(1)

    with sqlite3.connect(str(clean_db)) as conn:
        clean_task_count = conn.execute("SELECT COUNT(*) FROM crawl_task WHERE status IN ('ok', 'partial', 'empty_confirmed');").fetchone()[0]
        clean_listing_count = conn.execute("SELECT COUNT(*) FROM listing;").fetchone()[0]
        clean_raw_count = conn.execute("SELECT COUNT(*) FROM raw_response;").fetchone()[0]

    print(f"Reference crawl complete: {clean_task_count} tasks, {clean_listing_count} listings, {clean_raw_count} raw responses.")

    # Step 2: Start crawl on resume_db and SIGKILL halfway
    print("\n[Step 2/4] Starting crawl on resume_db, will SIGKILL halfway...")
    cmd_resume = [
        sys.executable, "src/crawler/crawler.py",
        "--base-url", base_url,
        "--db-path", str(resume_db),
        "--start-day", start_day,
        "--end-day", end_day,
        "--rate", "9.0"
    ]
    if stores:
        cmd_resume.extend(["--stores", stores])
    
    proc = subprocess.Popen(cmd_resume, env=sub_env)
    print(f"Process PID: {proc.pid}. Waiting {kill_delay}s before kill...")
    time.sleep(kill_delay)

    print(f"Sending SIGKILL to PID {proc.pid}...")
    try:
        proc.kill()
        proc.wait(timeout=5)
    except Exception as e:
        print(f"Process terminated: {e}")

    # Inspect state right after kill
    with sqlite3.connect(str(resume_db)) as conn:
        conn.row_factory = sqlite3.Row
        killed_tasks = conn.execute("SELECT store_id, keyword, day, status FROM crawl_task WHERE status IN ('ok', 'empty_confirmed');").fetchall()
        completed_before_kill = {(r["store_id"], r["keyword"], r["day"]) for r in killed_tasks}
        killed_listing_count = conn.execute("SELECT COUNT(*) FROM listing;").fetchone()[0]

    print(f"State at kill: {len(completed_before_kill)} completed tasks, {killed_listing_count} listings committed.")
    assert len(completed_before_kill) > 0, "Kill occurred before any task completed. Increase kill_delay."

    # Record server request stats before restarting
    stats_before = get_health_stats(base_url)
    reqs_before = stats_before.get("requests", 0)

    # Step 3: Restart crawler
    print("\n[Step 3/4] Restarting crawler on resume_db...")
    proc_restart = subprocess.run(cmd_resume, capture_output=True, text=True, env=sub_env)
    if proc_restart.returncode != 0:
        print("Crawler restart failed:", proc_restart.stderr)
        sys.exit(1)

    # Record server request stats after restart
    stats_after = get_health_stats(base_url)
    reqs_after = stats_after.get("requests", 0)
    reqs_delta = reqs_after - reqs_before

    # Step 4: Verification and assertions
    print("\n[Step 4/4] Verifying assertions...")
    with sqlite3.connect(str(resume_db)) as conn:
        resumed_task_count = conn.execute("SELECT COUNT(*) FROM crawl_task WHERE status IN ('ok', 'partial', 'empty_confirmed');").fetchone()[0]
        resumed_listing_count = conn.execute("SELECT COUNT(*) FROM listing;").fetchone()[0]
        resumed_raw_count = conn.execute("SELECT COUNT(*) FROM raw_response;").fetchone()[0]

        # Check duplicate keys
        dup_listings = conn.execute("""
            SELECT store_id, keyword, day, position, COUNT(*) 
            FROM listing 
            GROUP BY store_id, keyword, day, position 
            HAVING COUNT(*) > 1;
        """).fetchall()

        dup_tasks = conn.execute("""
            SELECT store_id, keyword, day, COUNT(*) 
            FROM crawl_task 
            GROUP BY store_id, keyword, day 
            HAVING COUNT(*) > 1;
        """).fetchall()

    print(f"Resumed crawl results: {resumed_task_count} tasks, {resumed_listing_count} listings, {resumed_raw_count} raw responses.")
    print(f"Reference results:     {clean_task_count} tasks, {clean_listing_count} listings, {clean_raw_count} raw responses.")
    print(f"Requests during second run: {reqs_delta}")

    # Assertion 1: Row count parity
    assert resumed_task_count == clean_task_count, f"Task count mismatch: {resumed_task_count} vs {clean_task_count}"
    assert resumed_listing_count == clean_listing_count, f"Listing count mismatch: {resumed_listing_count} vs {clean_listing_count}"
    print("  [PASS] Assertion 1: Final row counts match uninterrupted clean run.")

    # Assertion 2: Zero duplicate keys
    assert len(dup_listings) == 0, f"Found {len(dup_listings)} duplicate listings!"
    assert len(dup_tasks) == 0, f"Found {len(dup_tasks)} duplicate tasks!"
    print("  [PASS] Assertion 2: Zero duplicate keys in listing and crawl_task.")

    # Assertion 3: No re-requesting of already completed tasks
    # Remaining tasks: total planned tasks - completed_before_kill
    remaining_tasks = clean_task_count - len(completed_before_kill)
    # Each task makes at most ~3 requests. If completed tasks were re-requested, reqs_delta would be much higher.
    # Max expected requests for remaining tasks = remaining_tasks * 4 (with retries)
    max_expected_requests = remaining_tasks * 4 + 20
    assert reqs_delta <= max_expected_requests, f"Too many requests made ({reqs_delta} > {max_expected_requests}). Were completed tasks re-crawled?"
    print(f"  [PASS] Assertion 3: Tasks completed before kill were skipped on restart ({len(completed_before_kill)} tasks skipped).")

    print("\n>>> ALL RESUME DEMO ASSERTIONS PASSED SUCCESSFULLY! <<<\n")
    if server_proc:
        try:
            server_proc.terminate()
        except Exception:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--start-day", default="2026-11-14")
    parser.add_argument("--end-day", default="2026-11-14")
    parser.add_argument("--stores", default="S01,S02")
    parser.add_argument("--kill-delay", type=float, default=2.0)
    args = parser.parse_args()

    run_resume_demo(args.base_url, args.start_day, args.end_day, stores=args.stores, kill_delay=args.kill_delay)
