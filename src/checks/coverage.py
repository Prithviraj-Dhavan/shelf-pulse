"""Coverage and completeness data quality check."""
from typing import List
from src.checks.base import BaseCheck, CheckResult

class CoverageCheck(BaseCheck):
    name: str = "coverage_check"

    def run(self, conn) -> List[CheckResult]:
        results: List[CheckResult] = []

        # 1. Fetch all stores, keywords, and distinct crawled days
        stores = [r["store_id"] for r in conn.execute("SELECT store_id FROM store;").fetchall()]
        keywords = [r["keyword"] for r in conn.execute("SELECT keyword FROM keyword;").fetchall()]
        days = [r["day"] for r in conn.execute("SELECT DISTINCT day FROM crawl_task ORDER BY day;").fetchall()]

        if not days:
            return results

        # 2. Fetch existing tasks
        task_rows = conn.execute("""
            SELECT day, store_id, keyword, status, total, pages_expected, pages_got, last_error
            FROM crawl_task;
        """).fetchall()

        task_map = {(r["day"], r["store_id"], r["keyword"]): dict(r) for r in task_rows}

        # 3. Check full grid for planned vs completed
        for d in days:
            for s in stores:
                for kw in keywords:
                    task = task_map.get((d, s, kw))
                    if not task or task["status"] == "pending":
                        results.append(CheckResult(
                            day=d, store_id=s, keyword=kw,
                            verdict="untrusted", check_name=self.name,
                            severity="critical", reason="Task was not executed or remains pending."
                        ))
                    elif task["status"] == "failed":
                        results.append(CheckResult(
                            day=d, store_id=s, keyword=kw,
                            verdict="untrusted", check_name=self.name,
                            severity="critical",
                            reason=f"Task failed: {task.get('last_error') or 'unknown error'}",
                            details={"attempts": task.get("attempts")}
                        ))
                    elif task["status"] == "partial":
                        results.append(CheckResult(
                            day=d, store_id=s, keyword=kw,
                            verdict="partial", check_name=self.name,
                            severity="warning",
                            reason=f"Task partial: fetched {task.get('pages_got')}/{task.get('pages_expected')} pages ({task.get('last_error')}). Page 1 valid for first-screen.",
                            details={"pages_got": task.get("pages_got"), "pages_expected": task.get("pages_expected")}
                        ))
                    elif task["status"] == "empty_confirmed":
                        results.append(CheckResult(
                            day=d, store_id=s, keyword=kw,
                            verdict="trusted", check_name=self.name,
                            severity="info",
                            reason="Search confirmed empty (total: 0) for this store trade area."
                        ))
                    elif task["status"] == "ok":
                        results.append(CheckResult(
                            day=d, store_id=s, keyword=kw,
                            verdict="trusted", check_name=self.name,
                            severity="info",
                            reason="Task completed and verified."
                        ))

        return results
