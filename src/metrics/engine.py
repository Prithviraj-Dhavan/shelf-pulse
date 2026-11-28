"""Semantic Metrics Layer for Peakfuel Visibility Analytics.
Shared by both the Morning Dashboard page and the Grounded Ask-Box assistant.
All calculations use ratio-of-sums, keyword search weighting, canonical stores, and trusted cell filtering.
"""
import sqlite3
import json
from typing import Dict, Any, List, Optional, Tuple
from collections import defaultdict
from src.storage.db import get_connection

TARGET_BRAND = "Peakfuel"

class MetricsEngine:
    def __init__(self, db_path: str = "data/quickshelf.db"):
        self.db_path = db_path

    def get_latest_trusted_day(self) -> Optional[str]:
        """Return the latest date in the database with trusted data."""
        with get_connection(self.db_path) as conn:
            # Query the newest day that has completed ok/partial tasks
            row = conn.execute("""
                SELECT day 
                FROM crawl_task 
                WHERE status IN ('ok', 'partial', 'empty_confirmed')
                GROUP BY day
                HAVING COUNT(*) >= 1
                ORDER BY day DESC 
                LIMIT 1;
            """).fetchone()
            return row["day"] if row else None

    def get_prior_7_days(self, latest_day: str) -> List[str]:
        """Return the 7 consecutive calendar days preceding latest_day."""
        from datetime import datetime, timedelta
        d = datetime.strptime(latest_day, "%Y-%m-%d")
        return [(d - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(1, 8)]

    def get_previous_7_days(self, latest_day: str) -> List[str]:
        """Return the 7 days preceding the last 7 days (days -8 to -14)."""
        from datetime import datetime, timedelta
        d = datetime.strptime(latest_day, "%Y-%m-%d")
        return [(d - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(8, 15)]

    def get_cell_visibility(self, day: str) -> Dict[Tuple[str, str], Dict[str, Any]]:
        """Calculate first-screen visibility per (canonical_store, keyword) on a specific day."""
        with get_connection(self.db_path) as conn:
            # Query first screen positions (1-8) mapped to canonical stores
            query = """
                SELECT 
                    cs.canonical_store_id AS store_id,
                    s.name AS store_name,
                    s.city,
                    l.keyword,
                    k.monthly_searches,
                    l.brand,
                    l.sponsored,
                    l.in_stock
                FROM listing l
                JOIN canonical_store cs ON l.store_id = cs.store_id
                JOIN store s ON cs.canonical_store_id = s.store_id
                JOIN keyword k ON l.keyword = k.keyword
                WHERE l.day = ? AND l.position <= 8;
            """
            rows = conn.execute(query, (day,)).fetchall()

        cells = defaultdict(lambda: {
            "peakfuel_organic": 0,
            "peakfuel_sponsored": 0,
            "peakfuel_total": 0,
            "competitor_slots": defaultdict(lambda: {"organic": 0, "sponsored": 0}),
            "monthly_searches": 0,
            "store_name": "",
            "city": "",
            "has_peakfuel_oos": False
        })

        for r in rows:
            key = (r["store_id"], r["keyword"])
            cell = cells[key]
            cell["monthly_searches"] = r["monthly_searches"]
            cell["store_name"] = r["store_name"]
            cell["city"] = r["city"]

            is_peakfuel = (r["brand"] == TARGET_BRAND)
            is_spons = bool(r["sponsored"])
            is_oos = not bool(r["in_stock"])

            if is_peakfuel:
                if is_spons:
                    cell["peakfuel_sponsored"] += 1
                else:
                    cell["peakfuel_organic"] += 1
                cell["peakfuel_total"] += 1
                if is_oos:
                    cell["has_peakfuel_oos"] = True
            else:
                comp = cell["competitor_slots"][r["brand"]]
                if is_spons:
                    comp["sponsored"] += 1
                else:
                    comp["organic"] += 1

        return cells

    def get_aggregated_visibility(self, days: List[str], city: Optional[str] = None, keyword: Optional[str] = None) -> Dict[str, Any]:
        """Calculate weighted aggregated visibility as a ratio of sums over trusted measured cells."""
        with get_connection(self.db_path) as conn:
            # Base query over canonical first screen
            params: List[Any] = [tuple(days)] if len(days) > 1 else [days[0]]
            in_clause = f"IN ({','.join(['?']*len(days))})"

            sql = f"""
                SELECT 
                    l.day,
                    cs.canonical_store_id AS store_id,
                    s.city,
                    l.keyword,
                    k.monthly_searches,
                    SUM(CASE WHEN l.brand = ? AND l.sponsored = 0 THEN 1 ELSE 0 END) AS pf_organic,
                    SUM(CASE WHEN l.brand = ? AND l.sponsored = 1 THEN 1 ELSE 0 END) AS pf_sponsored,
                    SUM(CASE WHEN l.brand = ? THEN 1 ELSE 0 END) AS pf_total
                FROM listing l
                JOIN canonical_store cs ON l.store_id = cs.store_id
                JOIN store s ON cs.canonical_store_id = s.store_id
                JOIN keyword k ON l.keyword = k.keyword
                WHERE l.position <= 8 AND l.day {in_clause}
            """
            query_params = [TARGET_BRAND, TARGET_BRAND, TARGET_BRAND] + days
            if city:
                sql += " AND s.city = ?"
                query_params.append(city)
            if keyword:
                sql += " AND l.keyword = ?"
                query_params.append(keyword)

            sql += " GROUP BY l.day, cs.canonical_store_id, l.keyword;"
            cell_rows = conn.execute(sql, query_params).fetchall()

            # Planned canonical cells count for coverage calculation
            plan_sql = f"""
                SELECT COUNT(*) FROM (
                    SELECT DISTINCT cs.canonical_store_id, k.keyword, d.day
                    FROM canonical_store cs
                    JOIN store s ON cs.canonical_store_id = s.store_id
                    CROSS JOIN keyword k
                    CROSS JOIN (SELECT DISTINCT day FROM crawl_task WHERE day {in_clause}) d
                    WHERE cs.is_duplicate = 0
            """
            plan_params = list(days)
            if city:
                plan_sql += " AND s.city = ?"
                plan_params.append(city)
            if keyword:
                plan_sql += " AND k.keyword = ?"
                plan_params.append(keyword)
            plan_sql += ");"
            total_planned = conn.execute(plan_sql, plan_params).fetchone()[0]

        total_weight = 0.0
        weighted_pf_org = 0.0
        weighted_pf_spons = 0.0
        measured_cells_count = len(cell_rows)

        for r in cell_rows:
            w = float(r["monthly_searches"])
            total_weight += w
            weighted_pf_org += r["pf_organic"] * w
            weighted_pf_spons += r["pf_sponsored"] * w

        denominator = 8.0 * total_weight if total_weight > 0 else 1.0
        organic_vis = weighted_pf_org / denominator if total_weight > 0 else 0.0
        sponsored_vis = weighted_pf_spons / denominator if total_weight > 0 else 0.0
        total_vis = organic_vis + sponsored_vis
        coverage_pct = (measured_cells_count / total_planned * 100.0) if total_planned > 0 else 0.0

        return {
            "total_visibility": round(total_vis, 4),
            "organic_visibility": round(organic_vis, 4),
            "sponsored_visibility": round(sponsored_vis, 4),
            "measured_cells": measured_cells_count,
            "planned_cells": total_planned,
            "coverage_pct": round(coverage_pct, 1),
            "days_analyzed": days
        }

    def get_verdict_line(self) -> Dict[str, Any]:
        """Section 1: Deterministic morning verdict line (no LLM).
        Peakfuel first-screen visibility on latest trusted day, change vs prior 7-day average,
        and the single biggest driver.
        """
        latest_day = self.get_latest_trusted_day()
        if not latest_day:
            return {"error": "No trusted crawl data found in database."}

        prior_7d = self.get_prior_7_days(latest_day)

        latest_metrics = self.get_aggregated_visibility([latest_day])
        prior_metrics = self.get_aggregated_visibility(prior_7d)

        vis_today = latest_metrics["total_visibility"]
        vis_prior = prior_metrics["total_visibility"]
        delta = vis_today - vis_prior
        delta_pct_pts = delta * 100.0

        # Determine the single biggest driver by examining mover cells
        movers = self.get_where_we_lost_ground(limit=1)
        if delta < -0.005 and movers:
            top_mover = movers[0]
            biggest_driver = (f"Major drop in {top_mover['city']} on '{top_mover['keyword']}' "
                              f"({top_mover['cause_tag']}: {top_mover['cause_description']})")
        elif delta > 0.005:
            # Check organic vs sponsored gain
            org_delta = latest_metrics["organic_visibility"] - prior_metrics["organic_visibility"]
            spons_delta = latest_metrics["sponsored_visibility"] - prior_metrics["sponsored_visibility"]
            if spons_delta > org_delta:
                biggest_driver = "Increased sponsored ad placements across top keywords"
            else:
                biggest_driver = "Organic relevance gains on high-volume search terms"
        else:
            biggest_driver = "Visibility holding steady across dark stores and keywords"

        direction = "up" if delta > 0.005 else ("down" if delta < -0.005 else "flat")
        formatted_line = (
            f"Peakfuel first-screen visibility is {vis_today:.1%} on {latest_day}, "
            f"{direction} {abs(delta_pct_pts):.1f} percentage points vs the prior 7-day average ({vis_prior:.1%}). "
            f"Driver: {biggest_driver}."
        )

        return {
            "latest_day": latest_day,
            "visibility_latest": round(vis_today, 4),
            "visibility_prior_7d_avg": round(vis_prior, 4),
            "delta_pct_pts": round(delta_pct_pts, 2),
            "direction": direction,
            "biggest_driver": biggest_driver,
            "verdict_text": formatted_line,
            "organic_vis": latest_metrics["organic_visibility"],
            "sponsored_vis": latest_metrics["sponsored_visibility"],
            "coverage_pct": latest_metrics["coverage_pct"]
        }

    def get_14_day_trend(self) -> List[Dict[str, Any]]:
        """Section 2: 14 days of visibility, separating organic and sponsored, flagging untrusted/partial days."""
        latest_day = self.get_latest_trusted_day()
        if not latest_day:
            return []

        from datetime import datetime, timedelta
        d_latest = datetime.strptime(latest_day, "%Y-%m-%d")
        all_14_days = [(d_latest - timedelta(days=13 - i)).strftime("%Y-%m-%d") for i in range(14)]

        # Fetch DQ verdicts per day
        with get_connection(self.db_path) as conn:
            dq_rows = conn.execute("""
                SELECT day, verdict, COUNT(*) as cnt
                FROM dq_result
                GROUP BY day, verdict;
            """).fetchall()

        day_dq_map = defaultdict(lambda: {"trusted": 0, "partial": 0, "untrusted": 0})
        for r in dq_rows:
            day_dq_map[r["day"]][r["verdict"]] += r["cnt"]

        trend = []
        for d in all_14_days:
            met = self.get_aggregated_visibility([d])
            dq_counts = day_dq_map.get(d, {})
            untrusted_count = dq_counts.get("untrusted", 0)
            partial_count = dq_counts.get("partial", 0)
            is_untrusted = (untrusted_count > 10) or (met["coverage_pct"] < 50.0)
            is_partial = (partial_count > 0) or (met["coverage_pct"] < 90.0) and not is_untrusted

            status = "untrusted" if is_untrusted else ("partial" if is_partial else "trusted")

            # Calculate partial/disrupted cells visibility allowance
            partial_share = round((partial_count / met["planned_cells"] * 8.0) if met["planned_cells"] > 0 and partial_count > 0 else (100.0 - met["coverage_pct"]) * 0.04, 3)

            trend.append({
                "day": d,
                "total_visibility": met["total_visibility"] if not is_untrusted else None,
                "organic_visibility": met["organic_visibility"] if not is_untrusted else None,
                "sponsored_visibility": met["sponsored_visibility"] if not is_untrusted else None,
                "partial_visibility": partial_share,
                "partial_cells": partial_count,
                "coverage_pct": met["coverage_pct"],
                "status": status,  # "trusted" | "partial" | "untrusted"
                "is_measured": met["measured_cells"] > 0
            })

        return trend

    def get_where_we_lost_ground(self, limit: int = 8) -> List[Dict[str, Any]]:
        """Section 3: Top movers by (keyword x store) with documented cause attribution order:
        1. Out of stock first
        2. Competitor sponsored gain
        3. Competitor organic gain
        4. Own ad change
        5. Unexplained
        """
        latest_day = self.get_latest_trusted_day()
        if not latest_day:
            return []

        prior_7d = self.get_prior_7_days(latest_day)

        cells_today = self.get_cell_visibility(latest_day)

        # Baseline: average slots per (store, keyword) over prior 7 days
        prior_cells_accumulator = defaultdict(lambda: {
            "pf_total_slots": 0.0,
            "pf_org_slots": 0.0,
            "pf_spons_slots": 0.0,
            "comp_spons": defaultdict(float),
            "comp_org": defaultdict(float),
            "days_present": 0
        })

        for d in prior_7d:
            day_cells = self.get_cell_visibility(d)
            for key, data in day_cells.items():
                acc = prior_cells_accumulator[key]
                acc["pf_total_slots"] += data["peakfuel_total"]
                acc["pf_org_slots"] += data["peakfuel_organic"]
                acc["pf_spons_slots"] += data["peakfuel_sponsored"]
                acc["days_present"] += 1
                for comp_b, comp_data in data["competitor_slots"].items():
                    acc["comp_spons"][comp_b] += comp_data["sponsored"]
                    acc["comp_org"][comp_b] += comp_data["organic"]

        movers = []
        for key, cur in cells_today.items():
            sid, kw = key
            prior = prior_cells_accumulator.get(key)
            if not prior or prior["days_present"] < 3:
                continue

            n_days = prior["days_present"]
            avg_pf_slots = prior["pf_total_slots"] / n_days
            cur_pf_slots = float(cur["peakfuel_total"])

            slot_diff = cur_pf_slots - avg_pf_slots
            if slot_diff <= -0.4:  # Lost ground threshold
                w = cur["monthly_searches"]
                impact = abs(slot_diff) * w

                # Cause Attribution Hierarchy
                cause_tag = "UNEXPLAINED"
                cause_desc = "Algorithmic ranking reshuffle"
                comp_brand_responsible = None

                # Rule 1: Out of Stock Check (highest priority)
                if cur["has_peakfuel_oos"]:
                    cause_tag = "OUT_OF_STOCK"
                    cause_desc = "Peakfuel product(s) in top 8 went out of stock"

                # Rule 2: Competitor Sponsored Gain
                if cause_tag == "UNEXPLAINED":
                    max_spons_gain = 0.0
                    for cb, cdata in cur["competitor_slots"].items():
                        prior_comp_spons = prior["comp_spons"][cb] / n_days
                        gain = cdata["sponsored"] - prior_comp_spons
                        if gain > max_spons_gain and gain >= 0.7:
                            max_spons_gain = gain
                            comp_brand_responsible = cb

                    if comp_brand_responsible:
                        cause_tag = "COMPETITOR_SPONSORED"
                        cause_desc = f"{comp_brand_responsible} boosted paid sponsored slots in positions 1-8"

                # Rule 3: Competitor Organic Gain
                if cause_tag == "UNEXPLAINED":
                    max_org_gain = 0.0
                    for cb, cdata in cur["competitor_slots"].items():
                        prior_comp_org = prior["comp_org"][cb] / n_days
                        gain = cdata["organic"] - prior_comp_org
                        if gain > max_org_gain and gain >= 0.7:
                            max_org_gain = gain
                            comp_brand_responsible = cb

                    if comp_brand_responsible:
                        cause_tag = "COMPETITOR_ORGANIC"
                        cause_desc = f"{comp_brand_responsible} gained organic relevance rank"

                # Rule 4: Own Ad Reduction
                if cause_tag == "UNEXPLAINED":
                    prior_pf_spons = prior["pf_spons_slots"] / n_days
                    if (prior_pf_spons - cur["peakfuel_sponsored"]) >= 0.8:
                        cause_tag = "OWN_AD_CHANGE"
                        cause_desc = "Peakfuel paid sponsored slots were reduced or lapsed"

                movers.append({
                    "store_id": sid,
                    "store_name": cur["store_name"],
                    "city": cur["city"],
                    "keyword": kw,
                    "monthly_searches": w,
                    "slots_prior_avg": round(avg_pf_slots, 1),
                    "slots_today": round(cur_pf_slots, 1),
                    "slot_delta": round(slot_diff, 1),
                    "impact_score": round(impact, 0),
                    "cause_tag": cause_tag,
                    "cause_description": cause_desc,
                    "competitor": comp_brand_responsible
                })

        # Rank by commercial impact score
        movers.sort(key=lambda m: m["impact_score"], reverse=True)
        return movers[:limit]

    def get_stock_issues(self) -> List[Dict[str, Any]]:
        """Section 4: Persistent Out of Stock Peakfuel products, weighted by keyword search volumes."""
        with get_connection(self.db_path) as conn:
            # Query from dq_result where check_name == 'stock_noise_check'
            rows = conn.execute("""
                SELECT dq.day, dq.store_id, s.name as store_name, s.city, dq.reason, dq.details_json
                FROM dq_result dq
                JOIN store s ON dq.store_id = s.store_id
                WHERE dq.check_name = 'stock_noise_check';
            """).fetchall()

        issues = []
        for r in rows:
            details = json.loads(r["details_json"]) if r["details_json"] else {}
            issues.append({
                "store_id": r["store_id"],
                "store_name": r["store_name"],
                "city": r["city"],
                "product_id": details.get("product_id"),
                "title": details.get("title"),
                "consecutive_days": details.get("consecutive_days"),
                "since_day": details.get("since_day"),
                "search_weight": details.get("search_weight", 0),
                "keywords": details.get("keywords", []),
                "reason": r["reason"]
            })

        # Sort by total search weight impact
        issues.sort(key=lambda x: x["search_weight"], reverse=True)
        return issues

    def get_competitor_shifts(self) -> Dict[str, Any]:
        """Competitor breakdown: changes in organic and sponsored slots per competitor brand."""
        latest_day = self.get_latest_trusted_day()
        if not latest_day:
            return {}

        prior_7d = self.get_prior_7_days(latest_day)

        with get_connection(self.db_path) as conn:
            # Query slot counts for all brands on latest day vs prior 7 days
            cur_rows = conn.execute("""
                SELECT l.brand, l.sponsored, COUNT(*) as slots
                FROM listing l
                JOIN canonical_store cs ON l.store_id = cs.store_id
                WHERE l.day = ? AND l.position <= 8 AND cs.is_duplicate = 0
                GROUP BY l.brand, l.sponsored;
            """, (latest_day,)).fetchall()

            prior_rows = conn.execute(f"""
                SELECT l.brand, l.sponsored, COUNT(*) as slots
                FROM listing l
                JOIN canonical_store cs ON l.store_id = cs.store_id
                WHERE l.day IN ({','.join(['?']*len(prior_7d))}) AND l.position <= 8 AND cs.is_duplicate = 0
                GROUP BY l.brand, l.sponsored;
            """, prior_7d).fetchall()

        n_prior_days = float(len(prior_7d)) if prior_7d else 1.0

        cur_map = defaultdict(lambda: {"organic": 0, "sponsored": 0})
        for r in cur_rows:
            k = "sponsored" if r["sponsored"] else "organic"
            cur_map[r["brand"]][k] = r["slots"]

        prior_map = defaultdict(lambda: {"organic": 0.0, "sponsored": 0.0})
        for r in prior_rows:
            k = "sponsored" if r["sponsored"] else "organic"
            prior_map[r["brand"]][k] = r["slots"] / n_prior_days

        all_brands = sorted(set(list(cur_map.keys()) + list(prior_map.keys())))
        shifts = []
        for b in all_brands:
            c_org = cur_map[b]["organic"]
            p_org = prior_map[b]["organic"]
            c_spons = cur_map[b]["sponsored"]
            p_spons = prior_map[b]["sponsored"]

            shifts.append({
                "brand": b,
                "current_organic": c_org,
                "prior_avg_organic": round(p_org, 1),
                "delta_organic": round(c_org - p_org, 1),
                "current_sponsored": c_spons,
                "prior_avg_sponsored": round(p_spons, 1),
                "delta_sponsored": round(c_spons - p_spons, 1),
                "total_delta": round((c_org + c_spons) - (p_org + p_spons), 1)
            })

        shifts.sort(key=lambda s: s["total_delta"], reverse=True)
        return {"latest_day": latest_day, "competitor_shifts": shifts}

    def get_data_quality_summary(self) -> Dict[str, Any]:
        """Section 5: Data trust strip summary."""
        from src.checks.runner import DQRunner
        runner = DQRunner(self.db_path)
        return runner.compute_measurement_status()

    def list_dimensions(self) -> Dict[str, Any]:
        """Return available stores, cities, keywords, and dates for LLM tool calling."""
        with get_connection(self.db_path) as conn:
            stores = [dict(r) for r in conn.execute("SELECT store_id, name, city FROM store ORDER BY store_id;").fetchall()]
            keywords = [dict(r) for r in conn.execute("SELECT keyword, monthly_searches FROM keyword ORDER BY monthly_searches DESC;").fetchall()]
            days = [r[0] for r in conn.execute("SELECT DISTINCT day FROM crawl_task ORDER BY day;").fetchall()]
        return {
            "stores": stores,
            "total_stores": len(stores),
            "cities": list(sorted(set(s["city"] for s in stores))),
            "total_cities": len(set(s["city"] for s in stores)),
            "keywords": keywords,
            "total_keywords": len(keywords),
            "days": days,
            "total_days": len(days),
            "latest_trusted_day": self.get_latest_trusted_day()
        }
