"""Unit tests for multi-provider LLM adapters, tool-calling formats, 429 retry, and fallback.
All network requests are mocked so tests run completely offline.
"""
import os
import json
import pytest
from unittest.mock import MagicMock, patch
import httpx

from src.assistant.llm_client import LLMAdapter

@pytest.fixture
def mock_db():
    return "data/quickshelf.db"

def test_out_of_scope_refusals(mock_db):
    """Verify that queries outside QuickShelf scope are refused without calling LLM."""
    adapter = LLMAdapter(db_path=mock_db)

    # Monetary ad spend
    res_spend = adapter.chat("How much did we spend on ads yesterday?")
    assert res_spend["answered_by"] == "refusal"
    assert "ad spend" in res_spend["answer"].lower()

    # Sales / Revenue
    res_sales = adapter.chat("What was our total revenue or sales volume?")
    assert res_sales["answered_by"] == "refusal"
    assert "sales transactions" in res_sales["answer"].lower()

    # Other platform
    res_blinkit = adapter.chat("Show me Blinkit search ranks")
    assert res_blinkit["answered_by"] == "refusal"
    assert "external platforms" in res_blinkit["answer"].lower()

    # Speculative forecast
    res_forecast = adapter.chat("Forecast our visibility for next month")
    assert res_forecast["answered_by"] == "refusal"
    assert "forecasts" in res_forecast["answer"].lower()

def test_deterministic_fallback_when_no_key(mock_db, monkeypatch):
    """Verify deterministic fallback is invoked when no API key is configured."""
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    adapter = LLMAdapter(db_path=mock_db)
    res = adapter.chat("What was our first-screen visibility yesterday?")
    assert res["answered_by"] == "fallback"
    assert res["grounded"] is True
    assert "visibility" in res["answer"].lower()

def test_429_retry_and_backoff(mock_db):
    """Verify that _post_with_retry backs off and retries on HTTP 429 status."""
    adapter = LLMAdapter(db_path=mock_db)

    req = httpx.Request("POST", "https://mock.api/chat")
    resp_429 = httpx.Response(status_code=429, headers={"Retry-After": "0.1"}, request=req)
    resp_200 = httpx.Response(status_code=200, json={"status": "ok"}, request=req)

    mock_client = MagicMock(spec=httpx.Client)
    mock_client.post.side_effect = [resp_429, resp_200]

    with patch("time.sleep") as mock_sleep:
        r = adapter._post_with_retry(
            client=mock_client,
            url="https://mock.api/chat",
            json_payload={"test": 1},
            headers={"Authorization": "Bearer test"},
            max_retries=3
        )
        assert r.status_code == 200
        assert mock_client.post.call_count == 2
        mock_sleep.assert_called_once()

def test_groq_adapter_tool_calling(mock_db, monkeypatch):
    """Verify Groq OpenAI-compatible tool calling loop."""
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test_groq_key")

    adapter = LLMAdapter(db_path=mock_db)

    # Turn 1: Model requests tool call get_visibility
    turn1_resp = httpx.Response(200, json={
        "choices": [{
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call_123",
                    "type": "function",
                    "function": {
                        "name": "get_visibility",
                        "arguments": json.dumps({"date": "2026-11-14"})
                    }
                }]
            }
        }]
    })

    # Turn 2: Model returns synthesized answer
    turn2_resp = httpx.Response(200, json={
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "Overall visibility on 2026-11-14 was 26.1%."
            }
        }]
    })

    with patch.object(adapter, "_post_with_retry", side_effect=[turn1_resp, turn2_resp]):
        res = adapter.chat("What was our visibility yesterday?")
        assert res["answered_by"] == "llm"
        assert "26.1%" in res["answer"]
        assert len(res["tool_calls"]) == 1
        assert res["tool_calls"][0]["tool"] == "get_visibility"

def test_openai_adapter_tool_calling(mock_db, monkeypatch):
    """Verify OpenAI tool calling adapter."""
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test_openai_key")

    adapter = LLMAdapter(db_path=mock_db)

    turn1_resp = httpx.Response(200, json={
        "choices": [{
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call_oai_1",
                    "type": "function",
                    "function": {
                        "name": "get_verdict",
                        "arguments": json.dumps({"date": "2026-11-14"})
                    }
                }]
            }
        }]
    })

    turn2_resp = httpx.Response(200, json={
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "Morning verdict for 2026-11-14: Visibility held steady at 26.1%."
            }
        }]
    })

    with patch.object(adapter, "_post_with_retry", side_effect=[turn1_resp, turn2_resp]):
        res = adapter.chat("What is our morning verdict?")
        assert res["answered_by"] == "llm"
        assert "Morning verdict" in res["answer"]
        assert len(res["tool_calls"]) == 1
        assert res["tool_calls"][0]["tool"] == "get_verdict"

def test_gemini_adapter_tool_calling(mock_db, monkeypatch):
    """Verify Gemini functionDeclarations and functionResponse tool calling adapter."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test_gemini_key")

    adapter = LLMAdapter(db_path=mock_db)

    turn1_resp = httpx.Response(200, json={
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [{
                    "functionCall": {
                        "name": "get_stockout_risks",
                        "args": {"date": "2026-11-14"}
                    }
                }]
            }
        }]
    })

    turn2_resp = httpx.Response(200, json={
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [{
                    "text": "There are 4 high-risk dark stores experiencing stockouts."
                }]
            }
        }]
    })

    with patch.object(adapter, "_post_with_retry", side_effect=[turn1_resp, turn2_resp]):
        res = adapter.chat("Which stores have stockout risks?")
        assert res["answered_by"] == "llm"
        assert "high-risk dark stores" in res["answer"]
        assert len(res["tool_calls"]) == 1
        assert res["tool_calls"][0]["tool"] == "get_stockout_risks"

def test_anthropic_adapter_tool_calling(mock_db, monkeypatch):
    """Verify Anthropic Messages API tool_use and tool_result adapter."""
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test_anthropic_key")

    adapter = LLMAdapter(db_path=mock_db)

    turn1_resp = httpx.Response(200, json={
        "content": [{
            "type": "tool_use",
            "id": "toolu_01",
            "name": "get_lost_ground",
            "input": {"date": "2026-11-14"}
        }]
    })

    turn2_resp = httpx.Response(200, json={
        "content": [{
            "type": "text",
            "text": "Peakfuel lost ground to Yoga Bar on 3 key dark stores."
        }]
    })

    with patch.object(adapter, "_post_with_retry", side_effect=[turn1_resp, turn2_resp]):
        res = adapter.chat("Where did we lose ground yesterday?")
        assert res["answered_by"] == "llm"
        assert "Yoga Bar" in res["answer"]
        assert len(res["tool_calls"]) == 1
        assert res["tool_calls"][0]["tool"] == "get_lost_ground"
