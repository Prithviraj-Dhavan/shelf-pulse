-- QuickShelf SQLite Storage Schema
-- Configured for concurrent read/write throughput using Write-Ahead Logging (WAL)

PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;

-- 1. Discovered dark stores
CREATE TABLE IF NOT EXISTS store (
    store_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- 2. Canonical store de-duplication mapping
-- Stores identified as sharing physical locations & duplicate SERP inventories map to a canonical ID
CREATE TABLE IF NOT EXISTS canonical_store (
    store_id TEXT PRIMARY KEY REFERENCES store(store_id),
    canonical_store_id TEXT NOT NULL REFERENCES store(store_id),
    is_duplicate INTEGER NOT NULL DEFAULT 0,
    reason TEXT NOT NULL
);

-- 3. Discovered tracked keywords with monthly search volumes
CREATE TABLE IF NOT EXISTS keyword (
    keyword TEXT PRIMARY KEY,
    monthly_searches INTEGER NOT NULL
);

-- 4. Crawl session execution metadata
CREATE TABLE IF NOT EXISTS crawl_run (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL DEFAULT 'running', -- running | completed | failed
    total_tasks INTEGER DEFAULT 0,
    completed_tasks INTEGER DEFAULT 0,
    failed_tasks INTEGER DEFAULT 0,
    partial_tasks INTEGER DEFAULT 0
);

-- 5. Atomic task tracking for crawl resumability
-- Every search combination (store, keyword, day) is a discrete task
CREATE TABLE IF NOT EXISTS crawl_task (
    store_id TEXT NOT NULL,
    keyword TEXT NOT NULL,
    day TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', -- pending | ok | partial | failed | empty_confirmed
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    total INTEGER,
    pages_expected INTEGER,
    pages_got INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (store_id, keyword, day)
);

-- 6. Raw compressed HTTP responses (re-playable without hitting upstream)
CREATE TABLE IF NOT EXISTS raw_response (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL,
    keyword TEXT NOT NULL,
    day TEXT NOT NULL,
    page INTEGER NOT NULL,
    status_code INTEGER NOT NULL,
    headers_json TEXT,
    payload_compressed BLOB NOT NULL,
    fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (store_id, keyword, day, page)
);

-- 7. Normalized SERP product listings
CREATE TABLE IF NOT EXISTS listing (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL REFERENCES store(store_id),
    keyword TEXT NOT NULL REFERENCES keyword(keyword),
    day TEXT NOT NULL,
    position INTEGER NOT NULL,
    product_id TEXT NOT NULL,
    title TEXT NOT NULL,
    brand TEXT NOT NULL,
    price REAL NOT NULL,
    mrp REAL NOT NULL,
    in_stock INTEGER NOT NULL, -- 1 for true, 0 for false
    sponsored INTEGER NOT NULL, -- 1 for true, 0 for false
    crawled_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (store_id, keyword, day, position)
);

-- 8. Data quality verification results per cell
CREATE TABLE IF NOT EXISTS dq_result (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    store_id TEXT NOT NULL,
    keyword TEXT NOT NULL,
    verdict TEXT NOT NULL, -- trusted | partial | untrusted
    check_name TEXT NOT NULL,
    severity TEXT NOT NULL, -- info | warning | critical
    reason TEXT NOT NULL,
    details_json TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for high-performance dashboard aggregation queries
CREATE INDEX IF NOT EXISTS idx_listing_lookup ON listing(day, store_id, keyword, position);
CREATE INDEX IF NOT EXISTS idx_listing_brand_stock ON listing(brand, in_stock, day);
CREATE INDEX IF NOT EXISTS idx_crawl_task_status ON crawl_task(status, day);
CREATE INDEX IF NOT EXISTS idx_dq_result_lookup ON dq_result(day, store_id, keyword, verdict);

-- 9. Analytical Views

-- Canonical first screen view (positions 1-8, with canonical store resolution)
CREATE VIEW IF NOT EXISTS v_canonical_first_screen AS
SELECT
    l.day,
    cs.canonical_store_id AS store_id,
    s.city,
    s.name AS store_name,
    l.keyword,
    k.monthly_searches,
    l.position,
    l.product_id,
    l.title,
    l.brand,
    l.price,
    l.mrp,
    l.in_stock,
    l.sponsored
FROM listing l
JOIN canonical_store cs ON l.store_id = cs.store_id
JOIN store s ON cs.canonical_store_id = s.store_id
JOIN keyword k ON l.keyword = k.keyword
WHERE l.position <= 8;

-- View summarizing task measurement states per cell
CREATE VIEW IF NOT EXISTS v_measurement_summary AS
SELECT
    t.day,
    t.store_id,
    t.keyword,
    t.status AS task_status,
    COALESCE(dq.verdict, CASE 
        WHEN t.status = 'ok' THEN 'trusted'
        WHEN t.status = 'partial' THEN 'partial'
        WHEN t.status = 'empty_confirmed' THEN 'trusted'
        ELSE 'untrusted'
    END) AS verdict,
    COALESCE(dq.reason, CASE 
        WHEN t.status = 'ok' THEN 'All pages successfully verified'
        WHEN t.status = 'partial' THEN 'Partial SERP (page 1 verified, subsequent pages failed)'
        WHEN t.status = 'empty_confirmed' THEN 'Legitimate empty catalog for city'
        ELSE t.last_error
    END) AS reason
FROM crawl_task t
LEFT JOIN dq_result dq ON t.day = dq.day AND t.store_id = dq.store_id AND t.keyword = dq.keyword;
