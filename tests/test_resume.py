"""Integration test for crawler resume and idempotency."""
import pytest
from scripts.demo_resume import run_resume_demo

def test_crawler_kill_and_resume_idempotency():
    """Verify that killing the crawler halfway and restarting it maintains full parity, zero duplicates, and skips completed tasks."""
    run_resume_demo(
        base_url="http://127.0.0.1:8765",
        start_day="2026-11-14",
        end_day="2026-11-14",
        stores="S01,S02",
        kill_delay=2.0
    )
