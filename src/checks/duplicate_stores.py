"""Duplicate and alias dark-store detection."""
from collections import defaultdict
from typing import List, Tuple
from src.checks.base import BaseCheck, CheckResult
from src.storage.db import upsert_canonical_store

class DuplicateStoreCheck(BaseCheck):
    name: str = "duplicate_store_check"

    def run(self, conn) -> List[CheckResult]:
        results: List[CheckResult] = []

        # 1. Fetch all stores with coordinates
        stores = [dict(r) for r in conn.execute("SELECT store_id, name, city, lat, lng FROM store;").fetchall()]
        if len(stores) < 2:
            return results

        # 2. Find candidate pairs with identical physical coordinates
        coord_map = defaultdict(list)
        for s in stores:
            coord_key = (round(s["lat"], 4), round(s["lng"], 4))
            coord_map[coord_key].append(s)

        candidate_pairs: List[Tuple[dict, dict]] = []
        for coord, matched_stores in coord_map.items():
            if len(matched_stores) > 1:
                for i in range(len(matched_stores)):
                    for j in range(i + 1, len(matched_stores)):
                        candidate_pairs.append((matched_stores[i], matched_stores[j]))

        # By default, map every store to itself as canonical first
        for s in stores:
            upsert_canonical_store(conn, s["store_id"], s["store_id"], is_duplicate=False, reason="Distinct physical store")

        if not candidate_pairs:
            return results

        # 3. For candidate pairs, compare SERP fingerprints across all (day, keyword)
        # Fetch page 1 ordered product_ids
        rows = conn.execute("""
            SELECT store_id, day, keyword, position, product_id
            FROM listing
            WHERE position <= 8
            ORDER BY store_id, day, keyword, position;
        """).fetchall()

        serp_fps = defaultdict(dict)
        for r in rows:
            serp_fps[(r["day"], r["keyword"])].setdefault(r["store_id"], []).append(r["product_id"])

        for s1, s2 in candidate_pairs:
            s1_id, s2_id = s1["store_id"], s2["store_id"]
            comparisons = 0
            identical = 0

            for (day, kw), store_dict in serp_fps.items():
                if s1_id in store_dict and s2_id in store_dict:
                    comparisons += 1
                    if store_dict[s1_id] == store_dict[s2_id]:
                        identical += 1

            if comparisons >= 5 and identical == comparisons:
                # 100% SERP match across all queries: physical duplicate/alias!
                # Elect the lower store_id as canonical
                canonical_id = min(s1_id, s2_id)
                alias_id = max(s1_id, s2_id)
                alias_name = s2["name"] if alias_id == s2_id else s1["name"]
                canonical_name = s1["name"] if canonical_id == s1_id else s2["name"]

                reason = (f"Identical coordinates ({s1['lat']}, {s1['lng']}) and 100% identical "
                          f"SERP rankings across {comparisons} queries. '{alias_name}' ({alias_id}) is an alias of '{canonical_name}' ({canonical_id}).")

                upsert_canonical_store(conn, alias_id, canonical_id, is_duplicate=True, reason=reason)
                conn.commit()

                results.append(CheckResult(
                    day="ALL", store_id=alias_id, keyword="ALL",
                    verdict="trusted", check_name=self.name,
                    severity="warning",
                    reason=reason,
                    details={"alias_store": alias_id, "canonical_store": canonical_id, "comparisons": comparisons}
                ))

        return results
