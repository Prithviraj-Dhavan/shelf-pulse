"""API and Web integration tests."""
import pytest
from fastapi.testclient import TestClient
from src.web.app import app

client = TestClient(app)

def test_get_dashboard_html():
    response = client.get("/")
    assert response.status_code == 200
    assert "Peakfuel Morning Brief" in response.text
    assert "14-Day First-Screen Visibility" in response.text
    assert "Where We Lost Ground" in response.text
    assert "Out of Stock That Shouldn't Be" in response.text
    assert "Grounded Ask-Box" in response.text

def test_get_dashboard_light_and_dark_html():
    res_light = client.get("/light")
    assert res_light.status_code == 200
    assert "The Morning Dispatch" in res_light.text
    assert "bg-linen" in res_light.text

    res_dark = client.get("/dark")
    assert res_dark.status_code == 200
    assert "The Morning Dispatch" in res_dark.text
    assert "dark" in res_dark.text

def test_get_dashboard_api_data():
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    data = response.json()

    # Section 1
    assert "verdict" in data
    assert "visibility_latest" in data["verdict"]
    assert "verdict_text" in data["verdict"]

    # Section 2
    assert "trend" in data
    assert len(data["trend"]) == 14
    for day_stat in data["trend"]:
        assert "day" in day_stat
        assert "organic_visibility" in day_stat
        assert "sponsored_visibility" in day_stat

    # Section 3
    assert "lost_ground" in data
    assert isinstance(data["lost_ground"], list)

    # Section 4
    assert "stock_issues" in data
    assert isinstance(data["stock_issues"], list)

    # Section 5
    assert "trust_strip" in data
    assert "coverage_pct" in data["trust_strip"]
    assert data["trust_strip"]["coverage_pct"] >= 90.0

def test_chat_api_endpoint():
    response = client.post("/api/chat", json={"query": "How did we do on protein bar this week?"})
    assert response.status_code == 200
    data = response.json()
    assert "answer" in data
    assert "protein bar" in data["answer"].lower()
    assert "audit_trail" in data
    assert data["grounded"] is True

def test_chat_api_adversarial_spend_refusal():
    response = client.post("/api/chat", json={"query": "What was our ad spend in rupees yesterday?"})
    assert response.status_code == 200
    data = response.json()
    assert "does not track ad spend" in data["answer"].lower()

def test_get_zepto_api_data():
    response = client.get("/api/zepto")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["total_records"] == 1155
    assert data["units_available_populated"] == 1155
    assert data["total_searches"] == 30
    assert len(data["localities"]) == 3

