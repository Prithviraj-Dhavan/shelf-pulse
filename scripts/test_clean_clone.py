"""Verify clean clone and run.bat setup in a fresh temporary directory."""
import os
import sys
import shutil
import subprocess
import tempfile
from pathlib import Path

def test_clean_clone():
    source_dir = r"d:\Netr Assignment"
    temp_dir = Path(tempfile.gettempdir()) / "shelf_pulse_clean_clone_test"

    if temp_dir.exists():
        print(f"Cleaning existing directory {temp_dir}...")
        shutil.rmtree(temp_dir, ignore_errors=True)

    print(f"Cloning from {source_dir} to {temp_dir}...")
    clone_res = subprocess.run(["git", "clone", source_dir, str(temp_dir)], capture_output=True, text=True)
    if clone_res.returncode != 0:
        print(f"FAILED: git clone exited with {clone_res.returncode}:\n{clone_res.stderr}")
        return False
    print("git clone completed successfully.")

    # Copy current working tree run scripts to test uncommitted changes
    for script_name in ["run.bat", "run.sh", "requirements.txt"]:
        src_file = Path(source_dir) / script_name
        if src_file.exists():
            shutil.copy2(src_file, temp_dir / script_name)

    # Run run.bat setup in temp_dir
    print(f"Running 'run.bat setup' in {temp_dir}...")
    setup_res = subprocess.run(["cmd.exe", "/c", "run.bat setup"], cwd=str(temp_dir), capture_output=True, text=True)
    print(setup_res.stdout)
    if setup_res.returncode != 0:
        print(f"FAILED: run.bat setup exited with {setup_res.returncode}:\n{setup_res.stderr}")
        return False

    # Check venv and python.exe
    venv_python = temp_dir / "venv" / "Scripts" / "python.exe"
    if not venv_python.exists():
        print(f"FAILED: {venv_python} was not created.")
        return False
    print(f"PASS: Virtual environment created at {venv_python}")

    # Check database initialization
    db_file = temp_dir / "data" / "quickshelf.db"
    if not db_file.exists():
        print(f"FAILED: {db_file} does not exist.")
        return False
    print(f"PASS: Database initialized at {db_file}")

    # Verify database tables
    verify_cmd = [
        str(venv_python),
        "-c",
        "import sqlite3; conn = sqlite3.connect('data/quickshelf.db'); "
        "tables = [r[0] for r in conn.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall()]; "
        "print('Initialized tables:', tables); assert len(tables) > 0"
    ]
    verify_res = subprocess.run(verify_cmd, cwd=str(temp_dir), capture_output=True, text=True)
    print(verify_res.stdout)
    if verify_res.returncode != 0:
        print(f"FAILED table verification: {verify_res.stderr}")
        return False

    print("ALL CLEAN CLONE SETUP CHECKS PASSED!")
    return True

if __name__ == "__main__":
    success = test_clean_clone()
    sys.exit(0 if success else 1)
