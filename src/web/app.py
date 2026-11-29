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

@app.get("/api/zepto")
def get_zepto_data():
    """Endpoint delivering the Part 1 Zepto live/HAR extracted dataset and metrics."""
    csv_path = PROJECT_ROOT / "part1_zepto/output/zepto_results.csv"
    prov_path = PROJECT_ROOT / "part1_zepto/output/provenance.json"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Zepto dataset not found.")
    
    import csv, json
    rows = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)
            
    prov = {}
    if prov_path.exists():
        try:
            with open(prov_path, "r", encoding="utf-8") as f:
                prov = json.load(f)
        except Exception:
            pass
            
    total_rows = len(rows)
    localities = sorted(list(set(r["locality"] for r in rows)))
    keywords = sorted(list(set(r["keyword"] for r in rows)))
    stores = sorted(list(set(r["store_id"] for r in rows)))
    sponsored_count = sum(1 for r in rows if r.get("sponsored (yes/no)", "").lower() in ["yes", "true", "1"])
    organic_count = total_rows - sponsored_count
    units_populated = sum(1 for r in rows if r.get("units available", "").strip() != "")
    
    by_locality = {}
    for loc in localities:
        loc_rows = [r for r in rows if r["locality"] == loc]
        by_locality[loc] = {
            "total_rows": len(loc_rows),
            "distinct_stores": list(set(r["store_id"] for r in loc_rows)),
            "keywords": list(set(r["keyword"] for r in loc_rows))
        }

    return JSONResponse({
        "status": "ok",
        "total_records": total_rows,
        "total_searches": len(localities) * len(keywords),
        "localities": localities,
        "keywords": keywords,
        "distinct_stores": stores,
        "by_locality": by_locality,
        "sponsored_count": sponsored_count,
        "organic_count": organic_count,
        "units_available_populated": units_populated,
        "source_mode": prov.get("summary", {}).get("source_mode", "har_replay"),
        "sample_records": rows[:30]
    })


# Mount static assets if needed
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.web.app:app", host="127.0.0.1", port=8000, reload=False)
