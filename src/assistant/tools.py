"""Semantic tools definition for LLM tool calling.
All tools call the exact same metric functions as the dashboard.
"""
from typing import Dict, Any, List, Optional
from src.metrics.engine import MetricsEngine

TOOL_DEFINITIONS = [
    {
        "name": "get_verdict",
        "description": "Get latest day summary verdict: Peakfuel first-screen visibility, change vs prior 7-day average, and biggest driver.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_visibility",
        "description": "Calculate first-screen visibility (organic, sponsored, total) for specified days, optionally filtered by city or keyword.",
        "parameters": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of dates in YYYY-MM-DD format. E.g. ['2026-11-14'] or a range."
                },
                "city": {
                    "type": "string",
                    "description": "Optional city filter (e.g. 'Bengaluru', 'Pune')."
                },
                "keyword": {
                    "type": "string",
                    "description": "Optional keyword filter (e.g. 'protein bar', 'peanut butter')."
                }
            },
            "required": ["days"]
        }
    },
    {
        "name": "get_lost_ground",
        "description": "Get top store x keyword cells where Peakfuel lost ground vs prior 7 days, with attributed causes (out-of-stock, competitor ads, competitor organic, own ad cut).",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of mover cells to return (default 5)."
                }
            },
            "required": []
        }
    },
    {
        "name": "get_stock_issues",
        "description": "Get persistent out-of-stock issues for Peakfuel products at dark stores (>= 3 consecutive days), ranked by search volume weight.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_competitor_shifts",
        "description": "Get competitor slot gains/losses in first screen (positions 1-8), split into organic and sponsored, comparing latest day vs prior 7 days.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "get_data_quality",
        "description": "Get data quality and trust status: coverage %, unmeasured cells, and measurement breakdown.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "list_dimensions",
        "description": "List all available dark stores, cities, tracked keywords, and valid crawl dates in the dataset.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": []
        }
    }
]

class ToolExecutor:
    def __init__(self, db_path: str = "data/quickshelf.db"):
        self.metrics = MetricsEngine(db_path)

    def execute(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch tool name to MetricsEngine method."""
        # Tool name aliases for model flexibility
        if name in ("get_dimensions", "dimensions"):
            name = "list_dimensions"
        elif name in ("get_movers", "get_lost_ground_movers", "lost_ground"):
            name = "get_lost_ground"
        elif name in ("get_competitors", "competitors"):
            name = "get_competitor_shifts"
        elif name in ("get_stockouts", "stockouts", "get_stock"):
            name = "get_stock_issues"

        if name == "get_verdict":
            return self.metrics.get_verdict_line()
        elif name == "get_visibility":
            days = args.get("days", [])
            city = args.get("city")
            keyword = args.get("keyword")
            if not days:
                latest = self.metrics.get_latest_trusted_day()
                days = [latest] if latest else []
            return self.metrics.get_aggregated_visibility(days=days, city=city, keyword=keyword)
        elif name == "get_lost_ground":
            limit = int(args.get("limit", 5))
            return {"movers": self.metrics.get_where_we_lost_ground(limit=limit)}
        elif name == "get_stock_issues":
            return {"persistent_stockouts": self.metrics.get_stock_issues()}
        elif name == "get_competitor_shifts":
            return self.metrics.get_competitor_shifts()
        elif name == "get_data_quality":
            return self.metrics.get_data_quality_summary()
        elif name == "list_dimensions":
            return self.metrics.list_dimensions()
        else:
            return {"error": f"Unknown tool: '{name}'"}
