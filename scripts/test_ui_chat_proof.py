import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os
import json
from starlette.testclient import TestClient
from src.web.app import app

client = TestClient(app)

QUESTIONS = [
    "How did Peakfuel do yesterday?",
    "Why did we drop in Bengaluru?",
    "Which products have persistent stockouts?",
    "Who is taking our slots in Pune?",
    "What was our ad spend on Blinkit last week?"
]

def run_proof():
    print("=== RUNNING 5 REAL QUESTIONS THROUGH /api/chat ===")
    results = []
    for idx, q in enumerate(QUESTIONS, 1):
        print(f"\n[Question {idx}]: '{q}'")
        resp = client.post("/api/chat", json={"query": q})
        print(f"Status Code: {resp.status_code}")
        data = resp.json()
        print(f"Answered By: {data.get('answered_by')}")
        print(f"Provider: {data.get('provider')} | Model: {data.get('model')}")
        print(f"Grounded: {data.get('grounded')}")
        print(f"Tool Calls Count: {len(data.get('audit_trail', []))}")
        for tc in data.get('audit_trail', []):
            print(f"  Tool: {tc.get('tool')} | Args: {tc.get('arguments')}")
        print(f"Answer:\n{data.get('answer')}")
        results.append({
            "question": q,
            "status_code": resp.status_code,
            "answered_by": data.get("answered_by"),
            "provider": data.get("provider"),
            "model": data.get("model"),
            "grounded": data.get("grounded"),
            "audit_trail": data.get("audit_trail"),
            "answer": data.get("answer")
        })

    with open("eval/ui_chat_proof.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print("\nSaved proof to eval/ui_chat_proof.json")

if __name__ == "__main__":
    run_proof()
