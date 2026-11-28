"""Grounded Ask-Box Assistant orchestrator."""
import logging
from typing import Dict, Any
from src.assistant.llm_client import LLMAdapter
from src.assistant.grounding_verifier import GroundingVerifier

logger = logging.getLogger("assistant")

class GroundedAssistant:
    def __init__(self, db_path: str = "data/quickshelf.db"):
        self.adapter = LLMAdapter(db_path)
        self.verifier = GroundingVerifier()

    def ask(self, query: str) -> Dict[str, Any]:
        """Process user query, verify numeric grounding, and format response."""
        response = self.adapter.chat(query)
        answer = response.get("answer", "")
        tool_calls = response.get("tool_calls", [])

        # Run automated numeric grounding check
        if tool_calls:
            tool_outputs = [tc.get("result", {}) for tc in tool_calls]
            verification = self.verifier.verify(answer, tool_outputs)
            grounded = verification["grounded"]
            unverified = verification["unverified_numbers"]
        else:
            # If no tools called (e.g. refused or greeting), treat as grounded
            grounded = True
            unverified = []

        # Construct audit trail
        audit_trail = [
            {
                "tool": tc.get("tool"),
                "arguments": tc.get("args"),
                "returned_data": tc.get("result")
            }
            for tc in tool_calls
        ]

        return {
            "answer": answer,
            "grounded": grounded,
            "unverified_numbers": unverified,
            "audit_trail": audit_trail,
            "has_llm_key": self.adapter.is_configured(),
            "provider": self.adapter.provider,
            "model": self.adapter.model,
            "answered_by": response.get("answered_by", "fallback")
        }
