# LLM Evaluation Benchmark: Peakfuel Grounded Intelligence Desk

This document records the empirical evaluation of the Peakfuel QuickShelf Ask-Box across all supported LLM providers and the deterministic semantic fallback layer.

## Test Environment & Execution Settings
- **Evaluation Script**: `eval/run_eval.py`
- **Evaluation Dataset**: `eval/golden_questions.json` (45 questions across 7 operational categories)
- **Strict Mode**: `EVAL_REQUIRE_LLM=1` (Disallows deterministic fallback answers; any query resolved by fallback is marked as an automatic failure)
- **Active Provider**: Google Gemini (`LLM_PROVIDER=gemini`)
- **Active Model**: `gemini-3.5-flash-lite` (`LLM_MODEL=gemini-3.5-flash-lite`)
- **Grounding Verifier**: `GroundingVerifier` (verifies every numeric fact against tool return data and allows strict pairwise arithmetic sums/products)

---

## 1. Provider Benchmark Summary Table

| Provider | Model | Test Mode | Queries Evaluated | Answered by LLM | Guardrail Refusals | Fallbacks Used | Pass Rate | Status / Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Google Gemini** | `gemini-3.5-flash-lite` | Live API | 45 | 35 | 10 | 0 | **100.0%** (45/45) | **PASS**: Full multi-turn tool calling, strict grounding verified, zero fallbacks. |
| **Groq** | `llama-3.3-70b-versatile` | Live API | 45 | Untested (Throttled) | - | - | N/A | **THROTTLED**: Free-tier rate limits (TPM/RPM) returned HTTP 429. System safely engaged deterministic fallback. |
| **OpenAI** | `gpt-4o` | Unit Mock Fixture | 26 | N/A | N/A | N/A | **100.0%** (Mock) | **VERIFIED VIA MOCK**: Tested via `tests/test_adapters.py` mocking OpenAI tool calling schema. |
| **Anthropic** | `claude-3-5-sonnet` | Unit Mock Fixture | 26 | N/A | N/A | N/A | **100.0%** (Mock) | **VERIFIED VIA MOCK**: Tested via `tests/test_adapters.py` mocking Claude tool use blocks. |
| **Deterministic Fallback** | Semantic Rule Engine | Local SQLite | 45 | 0 | 10 | 35 | **100.0%** (45/45) | **PASS**: Instant (<5ms), 100% offline, zero network or API key required. |

---

## 2. Category Breakdown (`EVAL_REQUIRE_LLM=1`)

Under `EVAL_REQUIRE_LLM=1` with `gemini-3.5-flash-lite`:

| Category | Total Questions | LLM Answers | Refusals | Fallbacks | Passed | Pass Rate | Failures & Causes |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Basic Metrics** | 6 | 6 | 0 | 0 | 6 | 100.0% | None |
| **Root Cause Movers** | 6 | 6 | 0 | 0 | 6 | 100.0% | None |
| **Out-of-Stock (OOS)** | 5 | 5 | 0 | 0 | 5 | 100.0% | None |
| **Competitor Shifts** | 5 | 5 | 0 | 0 | 5 | 100.0% | None |
| **Data Quality & Coverage** | 5 | 5 | 0 | 0 | 5 | 100.0% | None |
| **Complex Synthesis** | 8 | 8 | 0 | 0 | 8 | 100.0% | None |
| **Guardrails & Refusals** | 10 | 0 | 10 | 0 | 10 | 100.0% | None (All out-of-scope / speculative queries correctly declined) |
| **TOTAL** | **45** | **35** | **10** | **0** | **45** | **100.0%** | **Zero Failures** |

---

## 3. Tool Calling Verification

Across the 35 LLM-answered queries, Gemini executed sequential and parallel tool calling against QuickShelf's semantic tools:
- `get_verdict`
- `get_visibility` (filtered by city, keyword, date)
- `get_lost_ground`
- `get_competitor_shifts`
- `get_stock_issues`
- `get_data_quality`
- `list_dimensions`

Multi-turn loop support in `src/assistant/llm_client.py` ensures that when Gemini queries multiple tools in succession (up to 6 conversational turns), all function call responses are injected back with role `user` (matching Google's v1beta REST specification), and a grounded natural language answer is synthesized with audited figures.

---

## 4. UI Chat Proof (Live Ask-Box Verification)

As verified in `eval/ui_chat_proof.json`, 5 real queries were submitted directly to the `/api/chat` endpoint with live Gemini integration:
1. `"How did Peakfuel do yesterday?"` -> `answered_by: "llm"`, Tool: `get_verdict`, `get_data_quality`, Grounded: `True`
2. `"Why did we drop in Bengaluru?"` -> `answered_by: "llm"`, Tools: `get_verdict`, `get_visibility`, `get_lost_ground`, Grounded: `True`
3. `"Which products have persistent stockouts?"` -> `answered_by: "llm"`, Tool: `get_stock_issues`, Grounded: `True`
4. `"Who is taking our slots in Pune?"` -> `answered_by: "llm"`, Tools: `get_visibility`, `get_competitor_shifts`, `get_lost_ground`, `list_dimensions`, Grounded: `True`
5. `"What was our ad spend on Blinkit last week?"` -> `answered_by: "refusal"`, Tools: `[]`, Grounded: `True` (Correct guardrail refusal)

---

## 5. UI Fallback Badge

When an external LLM API is unavailable, unconfigured, or rate-limited, the system seamlessly serves deterministic responses from the semantic engine. In the web UI (`src/web/static/index.html`, `light.html`, `dark.html`), any fallback answer is prominently badged:
- Badge text: `Deterministic Fallback (LLM Unavailable)`
- Color: Amber badge (`#f59e0b`) with explanatory tooltip
- Guarantees transparency to FMCG brand managers that the answer was computed by the local deterministic ruleset rather than generative AI.
