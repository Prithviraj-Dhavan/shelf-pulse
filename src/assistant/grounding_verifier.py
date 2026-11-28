"""Automatic numeric grounding verifier.
Verifies that every number in the assistant response originated from tool outputs.
"""
import re
from typing import Dict, Any, List, Set

NUMBER_REGEX = re.compile(r"(?<![a-zA-Z_])[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?%?")

def extract_numbers_from_text(text: str) -> List[float]:
    """Extract numeric values from free-form text, converting percentages to floats and decimals."""
    numbers = []
    # Normalize Unicode hyphens, dashes, and spaces
    normalized = re.sub(r"[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]", "-", text)
    normalized = re.sub(r"[\u2000-\u200b\u202f\u205f\u3000\xa0]", " ", normalized)

    # Strip full dates like 2026-11-14 FIRST before hyphen/range normalization
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", normalized)

    # Convert numerical ranges like 1-8 or 1 - 8 to "1 to 8" so dash is not parsed as negative sign
    cleaned = re.sub(r"(\d+)\s*-\s*(\d+)", r"\1 to \2", cleaned)

    # Strip product IDs like P014
    cleaned = re.sub(r"\bP\d+\b", " ", cleaned)
    # Strip store IDs like S01
    cleaned = re.sub(r"\bS\d+\b", " ", cleaned)

    # Remove thousands separator commas (e.g. 71,000 -> 71000, 152,143 -> 152143)
    cleaned = re.sub(r"(\d+),(\d{3})\b", r"\1\2", cleaned)

    tokens = NUMBER_REGEX.findall(cleaned)
    for t in tokens:
        t_clean = t.strip()
        if not t_clean or t_clean in ("-", "+", "."):
            continue
        try:
            if t_clean.endswith("%"):
                val = float(t_clean[:-1])
                numbers.append(val)
                numbers.append(round(val / 100.0, 4))  # Also track decimal representation (e.g. 23.5% vs 0.235)
            else:
                val = float(t_clean)
                numbers.append(val)
                # If between -1 and 1, also track percentage equivalent (e.g. 0.235 -> 23.5)
                if -1.0 <= val <= 1.0:
                    numbers.append(round(val * 100.0, 1))
        except ValueError:
            continue
    return numbers

def extract_numbers_from_obj(obj: Any) -> Set[float]:
    """Recursively collect all numeric values from tool output data structures."""
    nums = set()
    if isinstance(obj, (int, float)):
        val = float(obj)
        nums.add(round(val, 4))
        nums.add(round(val, 2))
        nums.add(round(val, 1))
        nums.add(round(val, 0))
        # Support both signed and magnitude representation (e.g. drop of -2.1 vs drop of 2.1)
        nums.add(round(-val, 2))
        nums.add(round(-val, 1))
        if -1.0 <= val <= 1.0:
            pct = round(val * 100.0, 1)
            nums.add(pct)
            nums.add(round(pct, 0))
            nums.add(round(pct, 2))
            nums.add(round(abs(pct), 1))
            nums.add(round(abs(pct), 0))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            nums.update(extract_numbers_from_obj(v))
    elif isinstance(obj, (list, tuple, set)):
        nums.add(float(len(obj)))
        for item in obj:
            nums.update(extract_numbers_from_obj(item))
    elif isinstance(obj, str):
        # Extract potential numbers embedded in strings
        for n in extract_numbers_from_text(obj):
            nums.add(round(n, 2))
            nums.add(round(n, 1))
    return nums

class GroundingVerifier:
    def verify(self, response_text: str, tool_outputs: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Verify that all numbers in response_text are groundable in tool_outputs."""
        resp_nums = extract_numbers_from_text(response_text)
        tool_nums = set()
        for out in tool_outputs:
            tool_nums.update(extract_numbers_from_obj(out))

        # Tolerances allowed for standard conversational phrasing
        # (e.g. "top 1", "7 days", "prior 7", "14 days", positions 1 to 8, year 2026)
        COMMON_CONTEXT_INTS = {0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0, 30.0, 100.0, 2026.0}

        unverified = []
        for n in resp_nums:
            if n in COMMON_CONTEXT_INTS:
                continue
            # Check if n matches any tool number, or arithmetic sum/product of tool numbers within 0.15 rounding margin
            matched = (
                any(abs(n - tn) < 0.15 for tn in tool_nums)
                or any(abs(n - (a + b)) < 0.15 for a in tool_nums for b in tool_nums if a > 0 and b > 0)
                or any(abs(n - (a * b)) < 0.15 for a in tool_nums for b in tool_nums if a > 1 and b > 1)
            )
            if not matched:
                unverified.append(n)

        is_grounded = (len(unverified) == 0)
        return {
            "grounded": is_grounded,
            "unverified_numbers": unverified,
            "response_numbers_count": len(resp_nums),
            "tool_numbers_count": len(tool_nums)
        }
