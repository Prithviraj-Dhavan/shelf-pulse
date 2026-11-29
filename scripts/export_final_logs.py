"""Export, format, and redact the final conversation transcripts into ai_chat_logs/."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os
import shutil
import json
import re
from scripts.scan_and_redact import scan_and_redact_logs, scan_workspace, scan_git_history

LIVE_LOGS_DIR = Path(r"C:\Users\PRITHVIRAJ\.gemini\antigravity\brain\0501436c-ba18-4bc4-8374-f1f7f300ad49\.system_generated\logs")
LIVE_TRANSCRIPT = LIVE_LOGS_DIR / "transcript.jsonl"
DEST_DIR = Path("ai_chat_logs")

def export_logs():
    print(f"Exporting live transcript from {LIVE_TRANSCRIPT}...")
    if not LIVE_TRANSCRIPT.exists():
        raise FileNotFoundError(f"Cannot find live transcript at {LIVE_TRANSCRIPT}")

    dest_transcript = DEST_DIR / "transcript.jsonl"
    dest_session = DEST_DIR / "session_transcript.jsonl"
    dest_md = DEST_DIR / "session_transcript.md"

    # 1. Copy JSONL files
    shutil.copy2(LIVE_TRANSCRIPT, dest_transcript)
    shutil.copy2(LIVE_TRANSCRIPT, dest_session)
    print(f"Copied {LIVE_TRANSCRIPT.stat().st_size:,} bytes to {dest_transcript.name} and {dest_session.name}.")

    # 2. Generate clean, human-readable session_transcript.md
    print("Generating human-readable session_transcript.md...")
    md_lines = [
        "# AI Pair-Programming Session Transcript (Netr Founding Engineer Take-Home)\n",
        "Full transcript between Prithviraj (Candidate) and Antigravity (AI Assistant).\n",
        "---\n"
    ]

    with open(dest_transcript, "r", encoding="utf-8", errors="ignore") as f:
        for idx, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue

            entry_type = entry.get("type", "")
            source = entry.get("source", "")
            content = entry.get("content", "")
            tool_calls = entry.get("tool_calls", [])

            if entry_type == "USER_INPUT" or source == "USER_EXPLICIT":
                md_lines.append(f"\n\n### [USER_INPUT] (Step {idx})\n\n")
                md_lines.append(content.strip() + "\n")
                md_lines.append("\n---\n")
            elif content and source == "MODEL":
                md_lines.append(f"\n\n### [ASSISTANT] (Step {idx})\n\n")
                md_lines.append(content.strip() + "\n")
                md_lines.append("\n---\n")
            elif tool_calls:
                tool_names = [tc.get("name", "tool") for tc in tool_calls]
                md_lines.append(f"\n*Tool execution (Step {idx}): `{', '.join(tool_names)}`*\n")

    with open(dest_md, "w", encoding="utf-8") as f:
        f.writelines(md_lines)
    print(f"Generated {dest_md.name} ({dest_md.stat().st_size:,} bytes).")

    # 3. Run redaction on ai_chat_logs/
    print("\nRunning secret scan and redactions...")
    scan_and_redact_logs()

    # 4. Verify workspace and git history
    scan_workspace()
    scan_git_history()

    print("\n>>> ALL CHAT LOGS EXPORTED, FORMATTED, AND REDACTED SUCCESSFULLY! <<<\n")

if __name__ == "__main__":
    export_logs()
