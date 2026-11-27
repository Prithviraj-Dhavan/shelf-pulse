"""Unit tests for the Data Quality checks suite."""
import pytest
import sqlite3
from src.storage.db import (
    init_db, get_connection, upsert_stores, upsert_keywords,
    save_task_and_listings, upsert_canonical_store
)
from src.checks.coverage import CoverageCheck
from src.checks.serp_integrity import SerpIntegrityCheck
from src.checks.duplicate_stores import DuplicateStoreCheck
from src.checks.stock_noise import StockNoiseCheck
from src.checks.runner import DQRunner

@pytest.fixture
def check_db(tmp_path):
    db_file = str(tmp_path / "check_test.db")
    init_db(db_file)
    with get_connection(db_file) as conn:
        upsert_stores(conn, [
            {"store_id": "S01", "name": "Koramangala", "city": "Bengaluru", "lat": 12.93, "lng": 77.62},
            {"store_id": "S02", "name": "HSR", "city": "Bengaluru", "lat": 12.91, "lng": 77.64},
            {"store_id": "S03", "name": "Indiranagar", "city": "Bengaluru", "lat": 12.97, "lng": 77.64},
            {"store_id": "S07", "name": "Indiranagar 100ft", "city": "Bengaluru", "lat": 12.97, "lng": 77.64}, # duplicate
        ])
        upsert_keywords(conn, [
            {"keyword": "protein bar", "monthly_searches": 90000},
            {"keyword": "peanut butter", "monthly_searches": 70000}
        ])
        conn.commit()
    return db_file

def test_coverage_check_verdicts(check_db):
    conn = get_connection(check_db)
    # Insert one OK task, one partial task, one failed task
    save_task_and_listings(conn, "S01", "protein bar", "2026-11-05", "ok", 1, None, 8, 1, 1, [
        {"position": i, "product_id": f"P00{i}", "title": "Bar", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False}
        for i in range(1, 9)
    ])
    save_task_and_listings(conn, "S01", "peanut butter", "2026-11-05", "partial", 1, "502 upstream error", 16, 2, 1, [
        {"position": i, "product_id": f"P01{i}", "title": "Butter", "brand": "Peakfuel", "price": 150, "mrp": 150, "in_stock": True, "sponsored": False}
        for i in range(1, 9)
    ])
    save_task_and_listings(conn, "S02", "protein bar", "2026-11-05", "failed", 4, "server down", None, 1, 0, [])
    conn.commit()

    check = CoverageCheck()
    results = check.run(conn)

    res_map = {(r.store_id, r.keyword): r.verdict for r in results}
    assert res_map[("S01", "protein bar")] == "trusted"
    assert res_map[("S01", "peanut butter")] == "partial"
    assert res_map[("S02", "protein bar")] == "untrusted"
    conn.close()

def test_serp_integrity_catches_invalid_price_and_positions(check_db):
    conn = get_connection(check_db)
    # 1. Price > MRP
    save_task_and_listings(conn, "S01", "protein bar", "2026-11-05", "ok", 1, None, 2, 1, 1, [
        {"position": 1, "product_id": "P001", "title": "Bar 1", "brand": "Peakfuel", "price": 150, "mrp": 100, "in_stock": True, "sponsored": False}, # invalid price > mrp
        {"position": 2, "product_id": "P002", "title": "Bar 2", "brand": "Peakfuel", "price": 80, "mrp": 100, "in_stock": True, "sponsored": False}
    ])
    # 2. Non-contiguous positions
    save_task_and_listings(conn, "S02", "protein bar", "2026-11-05", "ok", 1, None, 2, 1, 1, [
        {"position": 1, "product_id": "P003", "title": "Bar 3", "brand": "Peakfuel", "price": 80, "mrp": 100, "in_stock": True, "sponsored": False},
        {"position": 3, "product_id": "P004", "title": "Bar 4", "brand": "Peakfuel", "price": 80, "mrp": 100, "in_stock": True, "sponsored": False}  # gap: 1, 3
    ])
    conn.commit()

    check = SerpIntegrityCheck()
    results = check.run(conn)

    s1_issues = [r for r in results if r.store_id == "S01" and r.verdict == "untrusted"]
    s2_issues = [r for r in results if r.store_id == "S02" and r.verdict == "untrusted"]

    assert len(s1_issues) >= 1
    assert "price exceeds MRP" in s1_issues[0].reason

    assert len(s2_issues) >= 1
    assert "Non-contiguous SERP positions" in s2_issues[0].reason
    conn.close()

def test_duplicate_store_detection(check_db):
    conn = get_connection(check_db)
    # S03 and S07 share coordinates (12.97, 77.64). Insert identical SERPs across 5 days
    for day_num in range(1, 6):
        d = f"2026-11-0{day_num}"
        listings = [
            {"position": i, "product_id": f"P0{i}", "title": f"Product {i}", "brand": "Brawn", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False}
            for i in range(1, 9)
        ]
        save_task_and_listings(conn, "S03", "protein bar", d, "ok", 1, None, 8, 1, 1, listings)
        save_task_and_listings(conn, "S07", "protein bar", d, "ok", 1, None, 8, 1, 1, listings)
    conn.commit()

    check = DuplicateStoreCheck()
    results = check.run(conn)

    assert len(results) >= 1
    assert results[0].details["alias_store"] == "S07"
    assert results[0].details["canonical_store"] == "S03"

    # Verify canonical_store table
    canon = conn.execute("SELECT canonical_store_id, is_duplicate FROM canonical_store WHERE store_id = 'S07';").fetchone()
    assert canon["canonical_store_id"] == "S03"
    assert canon["is_duplicate"] == 1
    conn.close()

def test_stock_noise_filters_flicker_and_identifies_persistent(check_db):
    conn = get_connection(check_db)
    # P001: 1-day flicker on 2026-11-02 (should NOT be flagged as persistent)
    # P002: out of stock for 4 consecutive days (2026-11-02 to 2026-11-05) -> MUST be flagged
    days = ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"]
    for d in days:
        p1_stock = False if d == "2026-11-02" else True
        p2_stock = False if d in ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"] else True

        listings = [
            {"position": 1, "product_id": "P001", "title": "Flicker Bar", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": p1_stock, "sponsored": False},
            {"position": 2, "product_id": "P002", "title": "Hero Persistent Bar", "brand": "Peakfuel", "price": 120, "mrp": 120, "in_stock": p2_stock, "sponsored": False}
        ]
        save_task_and_listings(conn, "S01", "protein bar", d, "ok", 1, None, 2, 1, 1, listings)
    conn.commit()

    check = StockNoiseCheck()
    results = check.run(conn)

    flagged_pids = [r.details.get("product_id") for r in results]
    assert "P001" not in flagged_pids  # 1-day flicker ignored!
    assert "P002" in flagged_pids      # Persistent stockout captured!
    conn.close()
