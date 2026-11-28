"""Unit tests for the semantic metrics engine against hand-computed fixtures."""
import pytest
import sqlite3
from src.storage.db import (
    init_db, get_connection, upsert_stores, upsert_keywords,
    save_task_and_listings, upsert_canonical_store
)
from src.metrics.engine import MetricsEngine

@pytest.fixture
def metric_db(tmp_path):
    db_file = str(tmp_path / "metric_test.db")
    init_db(db_file)
    with get_connection(db_file) as conn:
        upsert_stores(conn, [
            {"store_id": "S01", "name": "Koramangala", "city": "Bengaluru", "lat": 12.93, "lng": 77.62},
            {"store_id": "S02", "name": "HSR", "city": "Bengaluru", "lat": 12.91, "lng": 77.64},
            {"store_id": "S03", "name": "Indiranagar", "city": "Bengaluru", "lat": 12.97, "lng": 77.64},
            {"store_id": "S07", "name": "Indiranagar 100ft", "city": "Bengaluru", "lat": 12.97, "lng": 77.64},
        ])
        upsert_canonical_store(conn, "S01", "S01", is_duplicate=False, reason="distinct")
        upsert_canonical_store(conn, "S02", "S02", is_duplicate=False, reason="distinct")
        upsert_canonical_store(conn, "S03", "S03", is_duplicate=False, reason="distinct")
        upsert_canonical_store(conn, "S07", "S03", is_duplicate=True, reason="alias")

        upsert_keywords(conn, [
            {"keyword": "protein bar", "monthly_searches": 90000},
            {"keyword": "matcha powder", "monthly_searches": 10000}
        ])
        conn.commit()
    return db_file

def test_ratio_of_sums_search_weighted_visibility(metric_db):
    """Hand-computed test fixture for ratio of sums:
    Cell 1: S01 x 'protein bar' (weight 90,000):
      Positions 1-8: 4 Peakfuel (2 organic, 2 sponsored), 4 Competitor
    Cell 2: S01 x 'matcha powder' (weight 10,000):
      Positions 1-8: 1 Peakfuel (1 organic, 0 sponsored), 7 Competitor
    
    Hand calculation:
    Numerator Organic   = (2 * 90,000) + (1 * 10,000) = 180,000 + 10,000 = 190,000
    Numerator Sponsored = (2 * 90,000) + (0 * 10,000) = 180,000
    Numerator Total     = 190,000 + 180,000 = 370,000
    Denominator         = 8 * (90,000 + 10,000) = 8 * 100,000 = 800,000

    Expected Organic Vis   = 190,000 / 800,000 = 0.2375
    Expected Sponsored Vis = 180,000 / 800,000 = 0.2250
    Expected Total Vis     = 370,000 / 800,000 = 0.4625
    """
    conn = get_connection(metric_db)
    day = "2026-11-05"

    # Cell 1: protein bar (weight 90k)
    c1_listings = [
        {"position": 1, "product_id": "P01", "title": "PF 1", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False},
        {"position": 2, "product_id": "P02", "title": "PF 2", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False},
        {"position": 3, "product_id": "P03", "title": "PF 3", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": True},
        {"position": 4, "product_id": "P04", "title": "PF 4", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": True},
        {"position": 5, "product_id": "P05", "title": "Brawn 1", "brand": "Brawn", "price": 90, "mrp": 100, "in_stock": True, "sponsored": False},
        {"position": 6, "product_id": "P06", "title": "Brawn 2", "brand": "Brawn", "price": 90, "mrp": 100, "in_stock": True, "sponsored": False},
        {"position": 7, "product_id": "P07", "title": "Brawn 3", "brand": "Brawn", "price": 90, "mrp": 100, "in_stock": True, "sponsored": False},
        {"position": 8, "product_id": "P08", "title": "Brawn 4", "brand": "Brawn", "price": 90, "mrp": 100, "in_stock": True, "sponsored": False},
    ]
    save_task_and_listings(conn, "S01", "protein bar", day, "ok", 1, None, 8, 1, 1, c1_listings)

    # Cell 2: matcha powder (weight 10k)
    c2_listings = [
        {"position": 1, "product_id": "P11", "title": "PF Matcha", "brand": "Peakfuel", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 2, "product_id": "P12", "title": "Coco 1", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 3, "product_id": "P13", "title": "Coco 2", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 4, "product_id": "P14", "title": "Coco 3", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 5, "product_id": "P15", "title": "Coco 4", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 6, "product_id": "P16", "title": "Coco 5", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 7, "product_id": "P17", "title": "Coco 6", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
        {"position": 8, "product_id": "P18", "title": "Coco 7", "brand": "Cocobloom", "price": 200, "mrp": 200, "in_stock": True, "sponsored": False},
    ]
    save_task_and_listings(conn, "S01", "matcha powder", day, "ok", 1, None, 8, 1, 1, c2_listings)
    conn.commit()
    conn.close()

    engine = MetricsEngine(metric_db)
    result = engine.get_aggregated_visibility([day])

    assert result["organic_visibility"] == 0.2375
    assert result["sponsored_visibility"] == 0.2250
    assert result["total_visibility"] == 0.4625
    assert result["measured_cells"] == 2

def test_cause_attribution_hierarchy(metric_db):
    """Test that cause attribution follows documented priority:
    1. Out of stock first
    2. Competitor sponsored
    3. Competitor organic
    4. Own ad reduction
    """
    conn = get_connection(metric_db)
    prior_days = [f"2026-11-0{i}" for i in range(1, 8)]
    latest_day = "2026-11-08"

    # Set up baseline for S01 x protein bar: 3 Peakfuel slots (1 sponsored, 2 organic)
    for d in prior_days:
        listings = [
            {"position": 1, "product_id": "P01", "title": "PF Spons", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": True},
            {"position": 2, "product_id": "P02", "title": "PF Org 1", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False},
            {"position": 3, "product_id": "P03", "title": "PF Org 2", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False},
        ] + [
            {"position": i, "product_id": f"P{i:02d}", "title": "Brawn", "brand": "Brawn", "price": 90, "mrp": 100, "in_stock": True, "sponsored": False}
            for i in range(4, 9)
        ]
        save_task_and_listings(conn, "S01", "protein bar", d, "ok", 1, None, 8, 1, 1, listings)

    # Case A: Latest day Peakfuel drops to 1 slot because product P02 is OOS
    oos_listings = [
        {"position": 1, "product_id": "P01", "title": "PF Spons", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": True},
        {"position": 2, "product_id": "P02", "title": "PF Org 1", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": False, "sponsored": False}, # OOS!
    ] + [
        {"position": i, "product_id": f"P{i:02d}", "title": "Brawn", "brand": "Brawn", "price": 90, "mrp": 100, "in_stock": True, "sponsored": False}
        for i in range(3, 9)
    ]
    save_task_and_listings(conn, "S01", "protein bar", latest_day, "ok", 1, None, 8, 1, 1, oos_listings)
    conn.commit()
    conn.close()

    engine = MetricsEngine(metric_db)
    movers = engine.get_where_we_lost_ground(limit=5)
    assert len(movers) >= 1
    assert movers[0]["cause_tag"] == "OUT_OF_STOCK"
    assert "out of stock" in movers[0]["cause_description"]
