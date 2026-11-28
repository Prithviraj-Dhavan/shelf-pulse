#!/usr/bin/env bash
set -e

# Auto-create virtual environment if missing
if [ ! -f "venv/bin/python" ]; then
    echo "[SETUP] Virtual environment not found. Creating venv..."
    if command -v uv >/dev/null 2>&1; then
        uv venv --seed venv
    elif command -v python3 >/dev/null 2>&1; then
        python3 -m venv venv
    elif command -v python >/dev/null 2>&1; then
        python -m venv venv
    else
        echo "[ERROR] Python 3 not found on PATH. Please install Python 3.10+."
        exit 1
    fi
fi

PYTHON="venv/bin/python"
PYTEST="venv/bin/pytest"

case "$1" in
    setup)
        echo "[SETUP] Installing requirements into venv..."
        if command -v uv >/dev/null 2>&1; then
            uv pip install -r requirements.txt --python "$PYTHON"
        else
            $PYTHON -m pip install -r requirements.txt
        fi
        echo "[SETUP] Initializing database at data/quickshelf.db..."
        $PYTHON -c "from src.storage.db import init_db; init_db('data/quickshelf.db')"
        echo "[SETUP] Setup completed successfully!"
        ;;
    crawl)
        $PYTHON src/crawler/crawler.py --db-path data/quickshelf.db --rate 8.5 --workers 8
        ;;
    crawl-resume-demo)
        $PYTHON scripts/demo_resume.py
        ;;
    checks)
        $PYTHON src/checks/runner.py
        ;;
    serve)
        $PYTHON -m uvicorn src.web.app:app --host 127.0.0.1 --port 8000
        ;;
    eval)
        $PYTHON eval/run_eval.py
        ;;
    test)
        if [ -f "$PYTEST" ]; then
            $PYTEST -v
        else
            $PYTHON -m pytest -v
        fi
        ;;
    all)
        $0 setup
        $0 crawl
        $0 checks
        $0 eval
        $0 test
        ;;
    *)
        echo "Usage: $0 {setup|crawl|crawl-resume-demo|checks|serve|eval|test|all}"
        exit 1
        ;;
esac
