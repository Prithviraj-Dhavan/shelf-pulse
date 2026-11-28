#!/usr/bin/env bash
set -e

PYTHON="venv/bin/python"
if [ ! -f "$PYTHON" ]; then
    PYTHON="python3"
fi

case "$1" in
    setup)
        $PYTHON -m pip install -r requirements.txt
        $PYTHON -c "from src.storage.db import init_db; init_db('data/quickshelf.db')"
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
        pytest -v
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
