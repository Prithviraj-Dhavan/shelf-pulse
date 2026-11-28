"""FastAPI backend serving the Morning Dashboard page and Ask-Box API."""
import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from src.metrics.engine import MetricsEngine
from src.assistant.assistant import GroundedAssistant

app = FastAPI(title="Peakfuel QuickShelf Intelligence", version="1.0.0")

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = os.environ.get("QUICKSHELF_DB_PATH", "data/quickshelf.db")
metrics = MetricsEngine(DB_PATH)
assistant = GroundedAssistant(DB_PATH)

class ChatRequest(BaseModel):
    query: str

@app.get("/")
def get_dashboard():
    """Serve the single-page morning dashboard."""
    html_file = STATIC_DIR / "index.html"
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="Dashboard index.html not found.")
    return FileResponse(str(html_file))

@app.get("/light")
def get_dashboard_light():
    """Serve the pristine Light Mode morning brief."""
    html_file = STATIC_DIR / "light.html"
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="light.html not found.")
    return FileResponse(str(html_file))

@app.get("/dark")
def get_dashboard_dark():
    """Serve the pristine Dark Mode morning brief."""
    html_file = STATIC_DIR / "dark.html"
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="dark.html not found.")
    return FileResponse(str(html_file))

@app.get("/api/dashboard")
def get_dashboard_data():
    """Consolidated endpoint delivering all 5 morning sections."""
    verdict = metrics.get_verdict_line()
    trend = metrics.get_14_day_trend()
    lost_ground = metrics.get_where_we_lost_ground(limit=10)
    stock_issues = metrics.get_stock_issues()
    competitors = metrics.get_competitor_shifts()
    dq = metrics.get_data_quality_summary()

    return JSONResponse({
        "verdict": verdict,
        "trend": trend,
        "lost_ground": lost_ground,
        "stock_issues": stock_issues,
        "competitors": competitors,
        "trust_strip": {
            "coverage_pct": dq.get("coverage_pct", 0),
            "total_cells": dq.get("total_cells", 0),
            "measured_count": dq.get("measured_count", 0),
            "partial_count": dq.get("partial_count", 0),
            "not_measured_count": dq.get("not_measured_count", 0),
            "latest_day": verdict.get("latest_day", "N/A"),
        },
        "not_measured_table": [
            row for row in dq.get("measurement_table", [])
            if row.get("measurement_status") in ("not measured", "first-screen-only")
        ]
    })

@app.post("/api/chat")
def chat(req: ChatRequest):
    """Ask-Box endpoint processing natural language queries with numeric grounding."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    
    result = assistant.ask(req.query.strip())
    return JSONResponse(result)

# Mount static assets if needed
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.web.app:app", host="127.0.0.1", port=8000, reload=False)
