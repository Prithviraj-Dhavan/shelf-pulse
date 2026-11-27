"""Temporal anomaly detection across days and store baselines."""
import statistics
from collections import defaultdict
from typing import List, Dict, Any
from src.checks.base import BaseCheck, CheckResult

class TemporalAnomalyCheck(BaseCheck):
    name: str = "temporal_anomaly_check"

    def run(self, conn) -> List[CheckResult]:
        results: List[CheckResult] = []

        # 1. Measure total listing rows per (store, day)
        store_day_counts = conn.execute("""
            SELECT day, store_id, COUNT(*) AS row_count
            FROM listing
            GROUP BY day, store_id;
        """).fetchall()

        store_daily_map = defaultdict(dict)
        for r in store_day_counts:
            store_daily_map[r["store_id"]][r["day"]] = r["row_count"]

        # Calculate store-level row baselines
        for store_id, days_data in store_daily_map.items():
            counts = list(days_data.values())
            if len(counts) < 4:
                continue
            mean_c = statistics.mean(counts)
            stdev_c = statistics.stdev(counts) if len(counts) > 1 else 0.0

            for day, count in days_data.items():
                if mean_c > 0 and (count < 0.5 * mean_c or (stdev_c > 0 and (mean_c - count) / stdev_c > 3.0)):
                    results.append(CheckResult(
                        day=day, store_id=store_id, keyword="ALL",
                        verdict="partial", check_name=self.name,
                        severity="warning",
                        reason=f"Sudden listing volume drop for store {store_id}: {count} rows vs baseline mean {mean_c:.1f}.",
                        details={"store_id": store_id, "row_count": count, "baseline_mean": mean_c}
                    ))

        # 2. Check for missing whole store-days
        all_days = [r[0] for r in conn.execute("SELECT DISTINCT day FROM crawl_task ORDER BY day;").fetchall()]
        all_stores = [r[0] for r in conn.execute("SELECT store_id FROM store;").fetchall()]

        for day in all_days:
            for store_id in all_stores:
                if day not in store_daily_map.get(store_id, {}):
                    # Check if tasks were planned/empty
                    task_states = conn.execute(
                        "SELECT status FROM crawl_task WHERE day = ? AND store_id = ?;", (day, store_id)
                    ).fetchall()
                    if not task_states or all(t["status"] == "failed" for t in task_states):
                        results.append(CheckResult(
                            day=day, store_id=store_id, keyword="ALL",
                            verdict="untrusted", check_name=self.name,
                            severity="critical",
                            reason=f"Whole store-day missing: zero data recorded for {store_id} on {day}."
                        ))

        # 3. Legitimate vs Unexplained Empty SERPs
        # Group empty tasks by (city, keyword, day)
        empty_tasks = conn.execute("""
            SELECT t.day, t.store_id, s.city, t.keyword, t.status
            FROM crawl_task t
            JOIN store s ON t.store_id = s.store_id
            WHERE t.status = 'empty_confirmed';
        """).fetchall()

        city_kw_empties = defaultdict(lambda: defaultdict(list))
        for r in empty_tasks:
            city_kw_empties[(r["city"], r["keyword"])][r["day"]].append(r["store_id"])

        # Count total stores per city
        city_store_counts = dict(conn.execute("SELECT city, COUNT(*) FROM store GROUP BY city;").fetchall())

        for (city, keyword), days_map in city_kw_empties.items():
            total_city_stores = city_store_counts.get(city, 1)
            for day, empty_stores in days_map.items():
                if len(empty_stores) == total_city_stores:
                    # Legitimate city-wide empty (e.g. matcha in Pune)
                    results.append(CheckResult(
                        day=day, store_id=empty_stores[0], keyword=keyword,
                        verdict="trusted", check_name=self.name,
                        severity="info",
                        reason=f"Legitimate catalog gap: '{keyword}' is not carried in city '{city}' across all {total_city_stores} dark stores."
                    ))
                else:
                    # Unexplained single-store empty while other stores in same city have results
                    for s in empty_stores:
                        results.append(CheckResult(
                            day=day, store_id=s, keyword=keyword,
                            verdict="partial", check_name=self.name,
                            severity="warning",
                            reason=f"Unexplained dark-store empty: '{keyword}' returned 0 results at {s}, but is available at other {city} stores."
                        ))

        return results
