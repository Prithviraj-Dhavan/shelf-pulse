"""Noise-aware stock classification separating baseline flicker from persistent stockouts."""
from collections import defaultdict
from typing import List, Dict, Any
from src.checks.base import BaseCheck, CheckResult

CONSECUTIVE_DAYS_THRESHOLD = 3

class StockNoiseCheck(BaseCheck):
    name: str = "stock_noise_check"

    def run(self, conn) -> List[CheckResult]:
        results: List[CheckResult] = []

        # 1. Fetch daily stock history for Peakfuel products across stores
        # Ordered chronologically
        query = """
            SELECT DISTINCT l.day, l.store_id, l.product_id, l.title, l.in_stock, l.keyword, k.monthly_searches
            FROM listing l
            JOIN keyword k ON l.keyword = k.keyword
            WHERE l.brand = 'Peakfuel'
            ORDER BY l.store_id, l.product_id, l.day;
        """
        rows = conn.execute(query).fetchall()

        # Group by (store_id, product_id)
        product_history = defaultdict(lambda: defaultdict(dict))
        product_titles = {}
        product_kw_weights = defaultdict(lambda: defaultdict(int))

        for r in rows:
            sid, pid, day = r["store_id"], r["product_id"], r["day"]
            product_history[sid][pid][day] = bool(r["in_stock"])
            product_titles[pid] = r["title"]
            product_kw_weights[pid][r["keyword"]] = max(product_kw_weights[pid][r["keyword"]], r["monthly_searches"])

        # Fetch all distinct sorted days in the dataset
        sorted_days = [r[0] for r in conn.execute("SELECT DISTINCT day FROM listing ORDER BY day;").fetchall()]

        for store_id, products in product_history.items():
            for product_id, day_stock_map in products.items():
                consecutive_oos = 0
                oos_start_day = None

                for day in sorted_days:
                    if day in day_stock_map:
                        in_stock = day_stock_map[day]
                        if not in_stock:
                            consecutive_oos += 1
                            if oos_start_day is None:
                                oos_start_day = day
                        else:
                            # Reset streak on recovery
                            if consecutive_oos >= CONSECUTIVE_DAYS_THRESHOLD:
                                self._record_persistent_oos(
                                    results, store_id, product_id, product_titles[product_id],
                                    oos_start_day, consecutive_oos, product_kw_weights[product_id]
                                )
                            consecutive_oos = 0
                            oos_start_day = None

                # Check if still OOS at the end of the window
                if consecutive_oos >= CONSECUTIVE_DAYS_THRESHOLD:
                    self._record_persistent_oos(
                        results, store_id, product_id, product_titles[product_id],
                        oos_start_day, consecutive_oos, product_kw_weights[product_id]
                    )

        return results

    def _record_persistent_oos(
        self, results: List[CheckResult], store_id: str, product_id: str, title: str,
        start_day: str, days_count: int, kw_weights: Dict[str, int]
    ):
        total_search_weight = sum(kw_weights.values())
        reason = (f"Persistent stockout: '{title}' ({product_id}) out of stock at store {store_id} "
                  f"for {days_count} consecutive days (since {start_day}). Impact search weight: {total_search_weight:,}.")
        results.append(CheckResult(
            day=start_day, store_id=store_id, keyword="ALL",
            verdict="trusted", check_name=self.name,
            severity="critical",
            reason=reason,
            details={
                "product_id": product_id,
                "title": title,
                "store_id": store_id,
                "consecutive_days": days_count,
                "since_day": start_day,
                "search_weight": total_search_weight,
                "keywords": list(kw_weights.keys())
            }
        ))
