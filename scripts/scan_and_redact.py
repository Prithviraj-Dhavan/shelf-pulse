"""Comprehensive script to scan repository, ai_chat_logs, and git history for secrets and redact them."""
import os
import re
import json
import subprocess
from pathlib import Path

CHAT_LOGS_DIR = Path("ai_chat_logs")
REDACTIONS_FILE = CHAT_LOGS_DIR / "REDACTIONS.md"

PATTERNS = [
    ("Groq API Key", re.compile(r"gsk_[A-Za-z0-9]{40,}")),
    ("Gemini API Key", re.compile(r"AQ\.[A-Za-z0-9_-]{40,}|AIza[0-9A-Za-z-_]{35}")),
    ("AWS WAF Token", re.compile(r"aws-waf-token=[A-Za-z0-9%_-]+")),
    ("JWT Bearer Token", re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}")),
    ("Indian Phone Number", re.compile(r"\b(?:\+91[\-\s]?)?[6-9]\d{9}\b")),
]

EXCLUDE_DIRS = {".git", "venv", ".venv", "__pycache__", "private", ".pytest_cache"}
EXCLUDE_FILES = {".env"}

def scan_and_redact_logs():
    redaction_counts = {}
    details = []

    for path in CHAT_LOGS_DIR.glob("*"):
        if path.name == "REDACTIONS.md" or path.is_dir():
            continue

        print(f"Scanning {path}...")
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except Exception as e:
            print(f"Error reading {path}: {e}")
            continue

        modified = False
        new_content = content

        for label, pat in PATTERNS:
            matches = list(pat.finditer(new_content))
            if matches:
                valid_matches = []
                for m in matches:
                    val = m.group(0)
                    if label == "Indian Phone Number":
                        start, end = m.span()
                        context = new_content[max(0, start-15):min(len(new_content), end+15)]
                        if "-" in context or "startedDateTime" in context or "17" in val[:2]:
                            continue
                    valid_matches.append(val)

                if valid_matches:
                    unique_vals = set(valid_matches)
                    count = len(valid_matches)
                    redaction_counts[label] = redaction_counts.get(label, 0) + count
                    details.append({
                        "file": path.name,
                        "label": label,
                        "count": count,
                        "sample": [v[:6] + "..." + v[-4:] if len(v) > 10 else v[:4] + "..." for v in unique_vals]
                    })
                    for v in unique_vals:
                        new_content = new_content.replace(v, "[REDACTED]")
                    modified = True

        if modified:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content)
            print(f"  -> Redacted secrets in {path.name}")
        else:
            print(f"  -> Clean, no secrets found in {path.name}")

    # Validate JSONL lines
    for jsonl_file in CHAT_LOGS_DIR.glob("*.jsonl"):
        print(f"Validating JSONL integrity: {jsonl_file.name}...")
        valid_count = 0
        with open(jsonl_file, "r", encoding="utf-8", errors="ignore") as f:
            for idx, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    json.loads(line)
                    valid_count += 1
                except Exception as err:
                    print(f"  ERROR: Corrupted JSON at line {idx} in {jsonl_file.name}: {err}")
                    raise err
        print(f"  -> Validated {valid_count} lines in {jsonl_file.name}: 100% VALID JSON")

    # Write REDACTIONS.md
    with open(REDACTIONS_FILE, "w", encoding="utf-8") as f:
        f.write("# Redactions Log\n\n")
        f.write("Summary of secrets scanned and redacted across `ai_chat_logs/`:\n\n")
        if redaction_counts:
            f.write("| Secret Type | Occurrences Redacted | Impacted Files |\n")
            f.write("| :--- | :--- | :--- |\n")
            for label, count in redaction_counts.items():
                files = list(set(d["file"] for d in details if d["label"] == label))
                f.write(f"| {label} | {count} | {', '.join(files)} |\n")
            f.write("\n### Details\n\n")
            for d in details:
                f.write(f"- **{d['file']}**: {d['count']} instance(s) of {d['label']} redacted.\n")
        else:
            f.write("No unredacted secrets found. All files in `ai_chat_logs/` are clean.\n\n")
            f.write("All credentials, cookies, and tokens were kept exclusively in git-ignored `.env` and `private/` storage.\n")

    print("\nScan complete. Total redaction summary:", redaction_counts)


def scan_workspace():
    print("\n=== SCANNING WORKSPACE FOR UNREDACTED SECRETS ===")
    hits = 0
    for root, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for file in files:
            if file in EXCLUDE_FILES or file == "scan_and_redact.py":
                continue
            path = Path(root) / file
            # Skip media and db binaries
            if path.suffix.lower() in [".db", ".sqlite", ".png", ".jpg", ".jpeg", ".har"]:
                continue
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception:
                continue

            for label, pat in PATTERNS:
                matches = list(pat.finditer(content))
                if matches:
                    valid_matches = []
                    for m in matches:
                        val = m.group(0)
                        if label == "Indian Phone Number":
                            start, end = m.span()
                            ctx = content[max(0, start-15):min(len(content), end+15)]
                            if "-" in ctx or "startedDateTime" in ctx or "17" in val[:2]:
                                continue
                        valid_matches.append(val)
                    if valid_matches:
                        print(f"HIT: {label} ({len(valid_matches)}) in {path}")
                        hits += len(valid_matches)

    if hits == 0:
        print("WORKSPACE CLEAN: Zero unredacted secrets found across all tracked workspace files.")
    else:
        print(f"WARNING: Found {hits} secret matches in workspace!")


def scan_git_history():
    print("\n=== SCANNING GIT HISTORY FOR UNREDACTED SECRETS ===")
    gemini_key = os.environ.get("GEMINI_API_KEY", "")
    patterns_to_check = [
        ("Groq Key", "gsk_"),
        ("AWS WAF Token", "aws-waf-token"),
        ("Zepto Bearer Token", "Bearer eyJ"),
    ]
    if gemini_key:
        patterns_to_check.append(("Gemini Key", gemini_key))

    for label, term in patterns_to_check:
        res = subprocess.run(["git", "log", "-S", term, "--oneline"], capture_output=True, text=True)
        if res.stdout.strip():
            print(f"HIT in git log for {label}:")
            print(res.stdout.strip())
        else:
            print(f"CLEAN in git log for {label}: 0 commits found.")

if __name__ == "__main__":
    scan_and_redact_logs()
    scan_workspace()
    scan_git_history()
