"""Unit tests for QuickShelf crawler with fault injection."""
import pytest
import httpx
import json
from src.storage.db import get_connection, init_db, upsert_stores, upsert_keywords
from src.crawler.crawler import QuickShelfCrawler
from src.crawler.rate_limiter import RateLimiter

@pytest.fixture
def mock_db(tmp_path):
    db_path = str(tmp_path / "test_crawl.db")
    init_db(db_path)
    with get_connection(db_path) as conn:
        upsert_stores(conn, [{"store_id": "S01", "name": "Test Store", "city": "Bengaluru", "lat": 12.9, "lng": 77.6}])
        upsert_keywords(conn, [{"keyword": "protein bar", "monthly_searches": 90000}])
        conn.commit()
    return db_path

def test_rate_limiter_pacing():
    limiter = RateLimiter(target_rate=50.0, burst_capacity=5.0)
    # Acquire 5 burst tokens
    for _ in range(5):
        limiter.acquire()
    # Pause
    limiter.pause(0.1)
    assert limiter.pause_until > 0

def test_crawler_handles_soft_empty_and_succeeds(mock_db):
    """Test that crawler detects missing 'total' on first attempt and retries successfully."""
    attempts = 0

    def custom_handler(request: httpx.Request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            # Silent failure: 200 without 'total'
            return httpx.Response(200, json={
                "store_id": "S01", "keyword": "protein bar", "day": "2026-11-05",
                "page": 1, "has_next": False, "results": []
            })
        else:
            # Valid response with 'total'
            return httpx.Response(200, json={
                "store_id": "S01", "keyword": "protein bar", "day": "2026-11-05",
                "page": 1, "total": 1, "has_next": False,
                "results": [{"position": 1, "product_id": "P01", "title": "Bar", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False}]
            })

    transport = httpx.MockTransport(custom_handler)
    client = httpx.Client(transport=transport, base_url="http://testserver")

    crawler = QuickShelfCrawler(db_path=mock_db, base_url="http://testserver")
    status = crawler.execute_task(client, "S01", "protein bar", "2026-11-05")

    assert status == "ok"
    assert attempts == 2  # Retried after soft empty

    with get_connection(mock_db) as conn:
        task = conn.execute("SELECT * FROM crawl_task WHERE store_id='S01'").fetchone()
        assert task["status"] == "ok"
        assert task["total"] == 1
        listing = conn.execute("SELECT * FROM listing WHERE store_id='S01'").fetchone()
        assert listing["brand"] == "Peakfuel"

def test_crawler_handles_502_upstream_partial(mock_db):
    """Test that 502 on page 2 marks task partial and retains page 1."""
    def custom_handler(request: httpx.Request):
        url = str(request.url)
        if "page=1" in url:
            return httpx.Response(200, json={
                "store_id": "S01", "keyword": "protein bar", "day": "2026-11-05",
                "page": 1, "total": 12, "has_next": True,
                "results": [{"position": i, "product_id": f"P{i}", "title": "Bar", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False} for i in range(1, 9)]
            })
        else:
            # Page 2 fails with 502
            return httpx.Response(502, json={"error": "upstream_unavailable"})

    transport = httpx.MockTransport(custom_handler)
    client = httpx.Client(transport=transport, base_url="http://testserver")

    crawler = QuickShelfCrawler(db_path=mock_db, base_url="http://testserver")
    status = crawler.execute_task(client, "S01", "protein bar", "2026-11-05")

    assert status == "partial"

    with get_connection(mock_db) as conn:
        task = conn.execute("SELECT * FROM crawl_task WHERE store_id='S01'").fetchone()
        assert task["status"] == "partial"
        assert task["pages_got"] == 1
        # Page 1 listings must be preserved
        listings = conn.execute("SELECT * FROM listing WHERE store_id='S01'").fetchall()
        assert len(listings) == 8

def test_crawler_quarantines_identity_mismatch(mock_db):
    """Test that response with mismatched store_id is quarantined."""
    def custom_handler(request: httpx.Request):
        return httpx.Response(200, json={
            "store_id": "S99",  # Mismatch! Requested S01
            "keyword": "protein bar", "day": "2026-11-05",
            "page": 1, "total": 1, "has_next": False,
            "results": [{"position": 1, "product_id": "P01", "title": "Bar", "brand": "Peakfuel", "price": 100, "mrp": 100, "in_stock": True, "sponsored": False}]
        })

    transport = httpx.MockTransport(custom_handler)
    client = httpx.Client(transport=transport, base_url="http://testserver")

    crawler = QuickShelfCrawler(db_path=mock_db, base_url="http://testserver")
    status = crawler.execute_task(client, "S01", "protein bar", "2026-11-05")

    assert status == "untrusted"

    with get_connection(mock_db) as conn:
        task = conn.execute("SELECT * FROM crawl_task WHERE store_id='S01'").fetchone()
        assert task["status"] == "untrusted"
        assert "identity_mismatch" in task["last_error"]
        # Mismatched listings must NOT be saved under S01
        listings = conn.execute("SELECT * FROM listing WHERE store_id='S01'").fetchall()
        assert len(listings) == 0
