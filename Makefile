# Netr Take-Home Makefile — Peakfuel QuickShelf Intelligence
ifeq ($(OS),Windows_NT)
    PYTHON = .\venv\Scripts\python.exe
    PYTEST = .\venv\Scripts\pytest.exe
    VENV_INIT = if not exist ".\venv\Scripts\python.exe" python -m venv venv
else
    PYTHON = venv/bin/python
    PYTEST = venv/bin/pytest
    VENV_INIT = test -f venv/bin/python || python3 -m venv venv
endif

.PHONY: setup crawl crawl-resume-demo checks serve eval test all clean

setup:
	$(VENV_INIT)
	$(PYTHON) -m pip install -r requirements.txt
	$(PYTHON) -c "from src.storage.db import init_db; init_db('data/quickshelf.db')"

crawl:
	$(PYTHON) src/crawler/crawler.py --db-path data/quickshelf.db --rate 8.5 --workers 8

crawl-resume-demo:
	$(PYTHON) scripts/demo_resume.py

checks:
	$(PYTHON) src/checks/runner.py

serve:
	$(PYTHON) -m uvicorn src.web.app:app --host 127.0.0.1 --port 8000

eval:
	$(PYTHON) eval/run_eval.py

test:
	$(PYTEST) -v

all: setup crawl checks eval test
