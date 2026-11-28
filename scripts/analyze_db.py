import sqlite3

conn = sqlite3.connect('data/quickshelf.db')
cur = conn.cursor()
cur.execute('SELECT sql FROM sqlite_master WHERE name="listing";')
print("=== SCHEMA FOR listing ===")
print(cur.fetchone()[0])

cur.execute('SELECT sql FROM sqlite_master WHERE type="view";')
print("\n=== VIEWS ===")
for row in cur.fetchall():
    print(row[0])

cur.execute('SELECT min(position), max(position), count(DISTINCT position), count(*) FROM listing;')
pos_info = cur.fetchone()
print(f"\nListing positions: min={pos_info[0]}, max={pos_info[1]}, distinct_positions={pos_info[2]}, total_rows={pos_info[3]}")

conn.close()
