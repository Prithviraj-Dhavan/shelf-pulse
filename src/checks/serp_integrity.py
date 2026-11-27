"""SERP integrity and product sanity checks."""
import re
from typing import List
from collections import defaultdict
from src.checks.base import BaseCheck, CheckResult

PRODUCT_ID_REGEX = re.compile(r"^P\d{3,}$")

class SerpIntegrityCheck(BaseCheck):
    name: str = "serp_integrity_check"

    def run(self, conn) -> List[CheckResult]:
        results: List[CheckResult] = []

        # Group listings by cell (day, store_id, keyword)
        query = """
            SELECT l.day, l.store_id, l.keyword, l.position, l.product_id, l.title, l.brand, l.price, l.mrp, l.in_stock, l.sponsored, t.total, t.status AS task_status
            FROM listing l
            JOIN crawl_task t ON l.day = t.day AND l.store_id = t.store_id AND l.keyword = t.keyword
            ORDER BY l.day, l.store_id, l.keyword, l.position;
        """
        rows = conn.execute(query).fetchall()

        cell_listings = defaultdict(list)
        for r in rows:
            cell_listings[(r["day"], r["store_id"], r["keyword"])].append(dict(r))

        for (day, store_id, keyword), items in cell_listings.items():
            task_status = items[0]["task_status"]
            expected_total = items[0]["total"]

            # 1. Check positions contiguous from 1
            positions = [item["position"] for item in items]
            expected_positions = list(range(1, len(items) + 1))
            if positions != expected_positions:
                results.append(CheckResult(
                    day=day, store_id=store_id, keyword=keyword,
                    verdict="untrusted", check_name=self.name,
                    severity="critical",
                    reason=f"Non-contiguous SERP positions: got {positions[:10]}...",
                    details={"positions": positions}
                ))
                continue

            # 2. Check total matches collected count (for full tasks)
            if task_status == "ok" and expected_total is not None and len(items) != expected_total:
                results.append(CheckResult(
                    day=day, store_id=store_id, keyword=keyword,
                    verdict="partial", check_name=self.name,
                    severity="warning",
                    reason=f"SERP item count mismatch: collected {len(items)} items, expected total {expected_total}.",
                    details={"collected": len(items), "expected": expected_total}
                ))

            # 3. Duplicate product_id check
            product_ids = [item["product_id"] for item in items]
            if len(product_ids) != len(set(product_ids)):
                duplicates = [pid for pid in set(product_ids) if product_ids.count(pid) > 1]
                results.append(CheckResult(
                    day=day, store_id=store_id, keyword=keyword,
                    verdict="untrusted", check_name=self.name,
                    severity="critical",
                    reason=f"Duplicate product IDs in single SERP: {duplicates}",
                    details={"duplicates": duplicates}
                ))
                continue

            # 4. Price & MRP Sanity Check
            price_anomalies = []
            for item in items:
                p, mrp = item["price"], item["mrp"]
                if p <= 0:
                    price_anomalies.append(f"{item['product_id']} non-positive price: {p}")
                elif p > mrp:
                    price_anomalies.append(f"{item['product_id']} price exceeds MRP: {p} > {mrp}")

            if price_anomalies:
                results.append(CheckResult(
                    day=day, store_id=store_id, keyword=keyword,
                    verdict="untrusted", check_name=self.name,
                    severity="critical",
                    reason=f"Price sanity failure: {', '.join(price_anomalies[:3])}",
                    details={"price_anomalies": price_anomalies}
                ))
                continue

            # 5. Product Catalog & ID format sanity
            invalid_pids = [item["product_id"] for item in items if not PRODUCT_ID_REGEX.match(item["product_id"])]
            if invalid_pids:
                results.append(CheckResult(
                    day=day, store_id=store_id, keyword=keyword,
                    verdict="untrusted", check_name=self.name,
                    severity="critical",
                    reason=f"Invalid product ID format detected: {invalid_pids[:3]}",
                    details={"invalid_pids": invalid_pids}
                ))
                continue

            # 6. Sponsored Distribution Anomaly Check
            # On quick commerce, sponsored slots are typically 1 to 4 per SERP (out of up to 24).
            # A SERP where > 50% of items are sponsored or 0 sponsored items on a major commercial keyword is an outlier.
            sponsored_count = sum(1 for item in items if item["sponsored"])
            spons_ratio = sponsored_count / len(items) if items else 0.0

            if spons_ratio > 0.5:
                results.append(CheckResult(
                    day=day, store_id=store_id, keyword=keyword,
                    verdict="trusted", check_name=self.name,
                    severity="warning",
                    reason=f"High sponsored density outlier: {sponsored_count}/{len(items)} ({spons_ratio:.1%}) sponsored items.",
                    details={"sponsored_count": sponsored_count, "total_items": len(items)}
                ))

        return results
