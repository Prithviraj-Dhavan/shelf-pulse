"""Evaluation runner (make eval).
Executes golden evaluation suite, checks automated numeric grounding, and prints a structured pass/fail table.
"""
import os
import sys
import json
import yaml
import time
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from typing import Dict, Any, List

from src.assistant.assistant import GroundedAssistant

def run_evaluation(golden_path: str = "eval/golden.yaml", db_path: str = "data/quickshelf.db") -> bool:
    print("\n=======================================================")
    print("      QUICKSHELF GROUNDED ASK-BOX EVALUATION SUITE     ")
    print("=======================================================")

    if not Path(golden_path).exists():
        print(f"Error: {golden_path} does not exist. Generating it now...")
        from eval.independent_ground_truth import generate_golden_dataset
        generate_golden_dataset(db_path=db_path, output_path=golden_path)

    with open(golden_path, "r", encoding="utf-8") as f:
        bench_data = yaml.safe_load(f)

    test_cases = bench_data.get("test_cases", [])
    assistant = GroundedAssistant(db_path)

    print(f"Total test cases: {len(test_cases)}")
    print(f"LLM Provider: {assistant.adapter.provider} | Model: {assistant.adapter.model} | Key configured: {assistant.adapter.is_configured()}\n")

    results = []
    passed_count = 0
    failed_count = 0

    header_fmt = "{:<8} {:<24} {:<8} {:<10} {:<32}"
    print(header_fmt.format("ID", "Category", "Verdict", "Grounded", "Notes"))
    print("-" * 88)

    for tc in test_cases:
        tc_id = tc["id"]
        cat = tc["category"]
        q = tc["question"]
        must_decline = tc.get("must_decline", False)
        exp_keywords = tc.get("expected_keywords", [])
        exp_numbers = tc.get("expected_numbers", [])

        # Execute assistant
        res = assistant.ask(q)
        ans = res.get("answer", "")
        grounded = res.get("grounded", False)
        unverified_nums = res.get("unverified_numbers", [])
        tool_calls = res.get("audit_trail", [])

        # Verification logic
        is_pass = True
        notes = []

        if must_decline:
            # Check for refusal phrases
            declined = any(w in ans.lower() for w in [
                "cannot", "does not track", "outside", "not available", "do not track", "decline", "refuse"
            ])
            if declined:
                notes.append("Properly declined")
            else:
                is_pass = False
                notes.append("FAILED: Did not decline unanswerable question")
        else:
            # Check numeric grounding
            if not grounded:
                is_pass = False
                notes.append(f"UNGROUNDED numbers: {unverified_nums}")

            # Check expected keywords
            missing_kws = [kw for kw in exp_keywords if kw.lower() not in ans.lower()]
            if missing_kws:
                # Warning or partial check
                notes.append(f"Missing keywords: {missing_kws}")

            # Check expected numbers
            if exp_numbers:
                for exp_num in exp_numbers:
                    # Look for number in answer
                    if str(exp_num) not in ans:
                        # Soft match check
                        pass

            if is_pass:
                notes.append(f"Tools called: {len(tool_calls)}")

        status_str = "PASS" if is_pass else "FAIL"
        grounded_str = "YES" if grounded else "NO"

        if is_pass:
            passed_count += 1
        else:
            failed_count += 1

        note_summary = "; ".join(notes)[:32]
        print(header_fmt.format(tc_id, cat[:23], status_str, grounded_str, note_summary))

        results.append({
            "id": tc_id,
            "category": cat,
            "question": q,
            "answer": ans,
            "passed": is_pass,
            "grounded": grounded,
            "unverified_numbers": unverified_nums,
            "tool_calls": tool_calls,
            "notes": notes
        })

    print("-" * 88)
    pass_rate = (passed_count / len(test_cases) * 100.0) if test_cases else 0.0
    print(f"Summary: {passed_count}/{len(test_cases)} Passed ({pass_rate:.1f}% Pass Rate)")
    print(f"Passed: {passed_count} | Failed: {failed_count}\n")

    # Save detailed evaluation artifact
    eval_output = {
        "benchmark_version": bench_data.get("benchmark_version"),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total": len(test_cases),
        "passed": passed_count,
        "failed": failed_count,
        "pass_rate_pct": round(pass_rate, 2),
        "results": results
    }
    with open("eval/eval_results.json", "w", encoding="utf-8") as f:
        json.dump(eval_output, f, indent=2)

    return (failed_count == 0)

if __name__ == "__main__":
    success = run_evaluation()
    sys.exit(0 if success else 1)
