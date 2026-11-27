"""Database interface for QuickShelf SQLite storage."""
import os
import sqlite3
import zlib
import json
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

DEFAULT_DB_PATH = os.environ.get("QUICKSHELF_DB_PATH", "data/quickshelf.db")
SCHEMA_PATH = Path(__file__).parent / "schema.sql"

def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Connect to SQLite database with WAL mode and row factory."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db(db_path: str = DEFAULT_DB_PATH) -> None:
    """Initialize database schema from schema.sql."""
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        schema_sql = f.read()
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)

def compress_payload(data: Any) -> bytes:
    """Compress JSON payload using zlib."""
    raw_bytes = json.dumps(data, separators=(",", ":")).encode("utf-8")
    return zlib.compress(raw_bytes, level=6)

def decompress_payload(blob: bytes) -> Any:
    """Decompress zlib blob back to JSON."""
    raw_bytes = zlib.decompress(blob)
    return json.loads(raw_bytes.decode("utf-8"))

def upsert_stores(conn: sqlite3.Connection, stores: List[Dict[str, Any]]) -> None:
    """Insert or update discovered stores."""
    sql = """
    INSERT INTO store (store_id, name, city, lat, lng)
    VALUES (?, ?, ?, ?, ?)
    ON CONFLICT(store_id) DO UPDATE SET
        name = excluded.name,
        city = excluded.city,
        lat = excluded.lat,
        lng = excluded.lng;
    """
    params = [(s["store_id"], s["name"], s["city"], s["lat"], s["lng"]) for s in stores]
    conn.executemany(sql, params)

def upsert_keywords(conn: sqlite3.Connection, keywords: List[Dict[str, Any]]) -> None:
    """Insert or update discovered keywords."""
    sql = """
    INSERT INTO keyword (keyword, monthly_searches)
    VALUES (?, ?)
    ON CONFLICT(keyword) DO UPDATE SET
        monthly_searches = excluded.monthly_searches;
    """
    params = [(k["keyword"], k["monthly_searches"]) for k in keywords]
    conn.executemany(sql, params)

def upsert_canonical_store(conn: sqlite3.Connection, store_id: str, canonical_id: str, is_duplicate: bool, reason: str) -> None:
    """Set canonical mapping for a store."""
    sql = """
    INSERT INTO canonical_store (store_id, canonical_store_id, is_duplicate, reason)
    VALUES (?, ?, ?, ?)
    ON CONFLICT(store_id) DO UPDATE SET
        canonical_store_id = excluded.canonical_store_id,
        is_duplicate = excluded.is_duplicate,
        reason = excluded.reason;
    """
    conn.execute(sql, (store_id, canonical_id, 1 if is_duplicate else 0, reason))

def save_raw_response(conn: sqlite3.Connection, store_id: str, keyword: str, day: str, page: int,
                      status_code: int, headers: dict, payload: Any) -> None:
    """Save compressed raw HTTP response."""
    blob = compress_payload(payload)
    headers_str = json.dumps(dict(headers)) if headers else "{}"
    sql = """
    INSERT INTO raw_response (store_id, keyword, day, page, status_code, headers_json, payload_compressed)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(store_id, keyword, day, page) DO UPDATE SET
        status_code = excluded.status_code,
        headers_json = excluded.headers_json,
        payload_compressed = excluded.payload_compressed,
        fetched_at = CURRENT_TIMESTAMP;
    """
    conn.execute(sql, (store_id, keyword, day, page, status_code, headers_str, blob))

def save_task_and_listings(conn: sqlite3.Connection, store_id: str, keyword: str, day: str,
                           status: str, attempts: int, last_error: Optional[str],
                           total: Optional[int], pages_expected: int, pages_got: int,
                           listings: List[Dict[str, Any]]) -> None:
    """Atomic write of task completion status and its normalized listings in one SQLite transaction."""
    # 1. Upsert task record
    task_sql = """
    INSERT INTO crawl_task (store_id, keyword, day, status, attempts, last_error, total, pages_expected, pages_got, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(store_id, keyword, day) DO UPDATE SET
        status = excluded.status,
        attempts = excluded.attempts,
        last_error = excluded.last_error,
        total = excluded.total,
        pages_expected = excluded.pages_expected,
        pages_got = excluded.pages_got,
        updated_at = CURRENT_TIMESTAMP;
    """
    conn.execute(task_sql, (store_id, keyword, day, status, attempts, last_error, total, pages_expected, pages_got))

    # 2. Delete existing listings for this cell to maintain idempotency
    conn.execute("DELETE FROM listing WHERE store_id = ? AND keyword = ? AND day = ?;", (store_id, keyword, day))

    # 3. Insert listings
    if listings:
        listing_sql = """
        INSERT INTO listing (store_id, keyword, day, position, product_id, title, brand, price, mrp, in_stock, sponsored)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        params = [
            (
                store_id,
                keyword,
                day,
                item["position"],
                item["product_id"],
                item["title"],
                item["brand"],
                float(item["price"]),
                float(item["mrp"]),
                1 if item["in_stock"] else 0,
                1 if item["sponsored"] else 0
            )
            for item in listings
        ]
        conn.executemany(listing_sql, params)
