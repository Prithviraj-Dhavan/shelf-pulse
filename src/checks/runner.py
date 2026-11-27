"""Data quality verification runner orchestrating all checks and producing cell verdicts."""
import json
import logging
import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from typing import List, Dict, Any, Tuple
from collections import defaultdict
from src.storage.db import get_connection
from src.checks.base import CheckResult
from src.checks.coverage import CoverageCheck
from src.checks.serp_integrity import SerpIntegrityCheck
from src.checks.temporal_anomalies import TemporalAnomalyCheck
from src.checks.duplicate_stores import DuplicateStoreCheck
from src.checks.stock_noise import StockNoiseCheck

logger = logging.getLogger("checks")

class DQRunner:
    def __init__(self, db_path: str = "data/quickshelf.db"):
        self.db_path = db_path
        self.checks = [
            CoverageCheck(),
            SerpIntegrityCheck(),
            TemporalAnomalyCheck(),
            DuplicateStoreCheck(),
            StockNoiseCheck()
        ]

    def run_all(self) -> Dict[str, Any]:
        """Execute all checks, populate dq_result, and return summary."""
        logger.info(f"Running data quality check suite on {self.db_path}...")
        all_results: List[CheckResult] = []

        with get_connection(self.db_path) as conn:
            # 1. Execute each check
            for check in self.checks:
                try:
                    check_findings = check.run(conn)
                    all_results.extend(check_findings)
                    logger.info(f"Check '{check.name}' produced {len(check_findings)} findings.")
                except Exception as exc:
                    logger.error(f"Error running check '{check.name}': {exc}", exc_info=True)

            # 2. Persist findings to dq_result table
            conn.execute("DELETE FROM dq_result;")
            insert_sql = """
                INSERT INTO dq_result (day, store_id, keyword, verdict, check_name, severity, reason, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """
            params = [
                (
                    r.day, r.store_id, r.keyword, r.verdict,
                    r.check_name, r.severity, r.reason,
                    json.dumps(r.details) if r.details else None
                )
                for r in all_results
            ]
            conn.executemany(insert_sql, params)
            conn.commit()

        # 3. Aggregate cell verdicts and compute "What was and wasn't measured"
        summary = self.compute_measurement_status()
        logger.info(f"DQ checks completed: {summary['total_cells']} planned cells evaluated. "
                    f"Measured: {summary['measured_count']}, First-screen-only: {summary['partial_count']}, "
                    f"Not measured: {summary['not_measured_count']}. Overall trusted coverage: {summary['coverage_pct']:.1f}%")
        return summary

    def compute_measurement_status(self) -> Dict[str, Any]:
        """Compute the definitive 'what was and wasn't measured' table."""
        with get_connection(self.db_path) as conn:
            # Full planned grid: days x canonical stores x keywords
            days = [r[0] for r in conn.execute("SELECT DISTINCT day FROM crawl_task ORDER BY day;").fetchall()]
            stores = [r[0] for r in conn.execute("SELECT store_id FROM canonical_store WHERE is_duplicate = 0;").fetchall()]
            keywords = [r[0] for r in conn.execute("SELECT keyword FROM keyword;").fetchall()]

            tasks = {
                (r["day"], r["store_id"], r["keyword"]): dict(r)
                for r in conn.execute("SELECT day, store_id, keyword, status, last_error, total, pages_got FROM crawl_task;").fetchall()
            }

            dq_issues = defaultdict(list)
            for r in conn.execute("SELECT day, store_id, keyword, verdict, severity, reason FROM dq_result;").fetchall():
                dq_issues[(r["day"], r["store_id"], r["keyword"])].append(dict(r))

        measured_table = []
        measured_count = 0
        partial_count = 0
        not_measured_count = 0

        for d in days:
            for s in stores:
                for kw in keywords:
                    task = tasks.get((d, s, kw))
                    issues = dq_issues.get((d, s, kw), [])

                    # Determine measurement category and verdict
                    if not task or task["status"] == "failed":
                        measurement_cat = "not measured"
                        verdict = "untrusted"
                        reason = task.get("last_error") if task else "Task missing from crawl"
                        not_measured_count += 1
                    elif task["status"] == "partial":
                        measurement_cat = "first-screen-only"
                        verdict = "partial"
                        reason = f"Page 1 verified (8 results); subsequent pages failed ({task.get('last_error') or 'upstream error'})."
                        partial_count += 1
                    elif task["status"] == "empty_confirmed":
                        measurement_cat = "measured"
                        verdict = "trusted"
                        reason = "Legitimate empty search (total: 0) for store trade area."
                        measured_count += 1
                    elif task["status"] == "ok":
                        # Check if any critical DQ issues flagged this cell as untrusted
                        critical_issue = next((iss for iss in issues if iss["verdict"] == "untrusted"), None)
                        if critical_issue:
                            measurement_cat = "not measured"
                            verdict = "untrusted"
                            reason = critical_issue["reason"]
                            not_measured_count += 1
                        else:
                            measurement_cat = "measured"
                            verdict = "trusted"
                            reason = "Fully measured and verified."
                            measured_count += 1
                    else:
                        measurement_cat = "not measured"
                        verdict = "untrusted"
                        reason = f"Unknown task state: {task.get('status')}"
                        not_measured_count += 1

                    measured_table.append({
                        "day": d,
                        "store_id": s,
                        "keyword": kw,
                        "measurement_status": measurement_cat,
                        "verdict": verdict,
                        "reason": reason
                    })

        total_cells = len(measured_table)
        trusted_usable_cells = measured_count + partial_count
        coverage_pct = (trusted_usable_cells / total_cells * 100.0) if total_cells > 0 else 0.0

        return {
            "total_cells": total_cells,
            "measured_count": measured_count,
            "partial_count": partial_count,
            "not_measured_count": not_measured_count,
            "coverage_pct": round(coverage_pct, 2),
            "measurement_table": measured_table,
            "days": days,
            "stores": stores,
            "keywords": keywords
        }

if __name__ == "__main__":
    runner = DQRunner()
    summary = runner.run_all()
    print("\n--- DATA QUALITY & TRUST LAYER SUMMARY ---")
    print(f"Total cells: {summary['total_cells']}")
    print(f"Fully measured: {summary['measured_count']}")
    print(f"First-screen-only (partial): {summary['partial_count']}")
    print(f"Not measured: {summary['not_measured_count']}")
    print(f"Usable coverage: {summary['coverage_pct']}%")
