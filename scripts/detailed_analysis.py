import json
import sqlite3
import csv
from collections import Counter, defaultdict

def run_all():
    print("=============================================================")
    print("                    DETAILED AUDIT SCRIPT                    ")
    print("=============================================================")

    # 1. DATABASE COVERAGE & PARTIAL CELLS
    print("\n--- 1. DATABASE COVERAGE & PARTIAL CELLS (quickshelf.db) ---")
    conn = sqlite3.connect('data/quickshelf.db')
    cur = conn.cursor()

    cur.execute("SELECT status, count(*) FROM crawl_task GROUP BY status;")
    print("Raw crawl_task status counts:", dict(cur.fetchall()))

    # Check deduplicated canonical cells
    cur.execute("""
        SELECT ct.status, count(*)
        FROM crawl_task ct
        JOIN canonical_store cs ON ct.store_id = cs.store_id
        WHERE cs.is_duplicate = 0
        GROUP BY ct.status;
    """)
    print("Canonical cells status counts (11 canonical stores):", dict(cur.fetchall()))

    # Fetch all partial cells
    cur.execute("""
        SELECT ct.day, ct.store_id, s.name, ct.keyword, ct.status, ct.pages_expected, ct.pages_got, ct.last_error
        FROM crawl_task ct
        JOIN store s ON ct.store_id = s.store_id
        JOIN canonical_store cs ON ct.store_id = cs.store_id
        WHERE ct.status = 'partial' AND cs.is_duplicate = 0
        ORDER BY ct.day, ct.store_id, ct.keyword;
    """)
    canonical_partials = cur.fetchall()
    print(f"Total canonical partial cells: {len(canonical_partials)}")
    for p in canonical_partials[:10]:
        print(f"  Day: {p[0]} | Store: {p[1]} ({p[2]}) | KW: '{p[3]}' | Pages: {p[6]}/{p[5]} | Error: {p[7]}")

    # Check unmeasured cells
    cur.execute("""
        SELECT ct.day, ct.store_id, ct.keyword, ct.status
        FROM crawl_task ct
        JOIN canonical_store cs ON ct.store_id = cs.store_id
        WHERE ct.status NOT IN ('ok', 'empty_confirmed', 'partial') AND cs.is_duplicate = 0;
    """)
    unmeasured = cur.fetchall()
    print(f"Total canonical unmeasured cells: {len(unmeasured)}")

    conn.close()

    # 2. PART 1: ROWS PER (LOCALITY, KEYWORD)
    print("\n--- 2. PART 1: ROWS PER (LOCALITY, KEYWORD) ---")
    with open('part1_zepto/output/zepto_results.csv', 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"Total rows in CSV: {len(rows)}")
    grid = defaultdict(lambda: defaultdict(int))
    store_counts = defaultdict(Counter)

    for r in rows:
        loc = r['locality'].split(',')[0].strip()
        kw = r['keyword']
        sid = r['store_id']
        grid[loc][kw] += 1
        store_counts[r['locality']][sid] += 1

    localities = sorted(list(grid.keys()))
    keywords = [
        "protein bar", "peanut butter", "greek yogurt", "cold coffee", "energy drink",
        "dark chocolate", "muesli", "ice cream", "chips", "paneer"
    ]

    header = f"{'Keyword':<18} | " + " | ".join([f"{loc:<15}" for loc in localities]) + " | Total"
    print(header)
    print("-" * len(header))
    for kw in keywords:
        line = f"{kw:<18} | "
        kw_total = 0
        for loc in localities:
            cnt = grid[loc][kw]
            kw_total += cnt
            line += f"{cnt:<15} | "
        line += f"{kw_total}"
        print(line)

    print("\n--- DISTINCT STORE IDS PER LOCALITY IN CSV ---")
    for loc, sids in store_counts.items():
        print(f"{loc}:")
        for sid, cnt in sids.most_common():
            print(f"  - {sid}: {cnt} rows")

    # 3. JSONL VALIDATION
    print("\n--- 3. JSONL VALIDATION AFTER REDACTION ---")
    for jsonl_name in ["ai_chat_logs/session_transcript.jsonl", "ai_chat_logs/transcript.jsonl"]:
        valid_lines = 0
        errors = 0
        with open(jsonl_name, "r", encoding="utf-8") as f:
            for l_idx, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    json.loads(line)
                    valid_lines += 1
                except Exception as e:
                    errors += 1
                    print(f"Error on line {l_idx} in {jsonl_name}: {e}")
        print(f"{jsonl_name}: {valid_lines} valid lines parsed, {errors} syntax errors.")

if __name__ == "__main__":
    run_all()
