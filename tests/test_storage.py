"""Unit tests for SQLite storage layer."""
import sqlite3
import pytest
from src.storage.db import (
    get_connection,
    init_db,
    compress_payload,
    decompress_payload,
    upsert_stores,
    upsert_keywords,
    upsert_canonical_store,
    save_raw_response,
    save_task_and_listings,
)

@pytest.fixture
def test_db(tmp_path):
    db_file = str(tmp_path / "test.db")
    init_db(db_file)
    return db_file

def test_init_db_creates_tables_and_pragmas(test_db):
    conn = get_connection(test_db)
    # Check pragmas
    mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    assert mode.lower() == "wal"
    fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
    assert fk == 1

    # Check tables exist
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()]
    assert "store" in tables
    assert "canonical_store" in tables
    assert "keyword" in tables
    assert "crawl_task" in tables
    assert "raw_response" in tables
    assert "listing" in tables
    assert "dq_result" in tables
    conn.close()

def test_compression_roundtrip():
    payload = {"results": [{"product_id": "P001", "title": "Test Bar", "price": 100}]}
    blob = compress_payload(payload)
    assert isinstance(blob, bytes)
    recovered = decompress_payload(blob)
    assert recovered == payload

def test_atomic_task_and_listing_save(test_db):
    conn = get_connection(test_db)
    # Insert prerequisite store and keyword
    upsert_stores(conn, [{"store_id": "S01", "name": "Koramangala", "city": "Bengaluru", "lat": 12.93, "lng": 77.62}])
    upsert_keywords(conn, [{"keyword": "protein bar", "monthly_searches": 90000}])
    conn.commit()

    listings = [
        {
            "position": 1, "product_id": "P001", "title": "Peakfuel Bar", "brand": "Peakfuel",
            "price": 99.0, "mrp": 120.0, "in_stock": True, "sponsored": False
        },
        {
            "position": 2, "product_id": "P002", "title": "Brawn Bar", "brand": "Brawn",
            "price": 85.0, "mrp": 100.0, "in_stock": True, "sponsored": True
        }
    ]

    with conn:
        save_task_and_listings(
            conn, store_id="S01", keyword="protein bar", day="2026-11-05",
            status="ok", attempts=1, last_error=None,
            total=2, pages_expected=1, pages_got=1, listings=listings
        )

    # Verify task row
    task = conn.execute("SELECT * FROM crawl_task WHERE store_id='S01'").fetchone()
    assert task["status"] == "ok"
    assert task["total"] == 2

    # Verify listings
    rows = conn.execute("SELECT * FROM listing WHERE store_id='S01' ORDER BY position").fetchall()
    assert len(rows) == 2
    assert rows[0]["brand"] == "Peakfuel"
    assert rows[0]["sponsored"] == 0
    assert rows[1]["brand"] == "Brawn"
    assert rows[1]["sponsored"] == 1

    # Idempotency check: re-saving replaces existing listings without duplication
    with conn:
        save_task_and_listings(
            conn, store_id="S01", keyword="protein bar", day="2026-11-05",
            status="ok", attempts=2, last_error=None,
            total=2, pages_expected=1, pages_got=1, listings=listings
        )

    rows2 = conn.execute("SELECT * FROM listing WHERE store_id='S01'").fetchall()
    assert len(rows2) == 2

    conn.close()
