# Comprehensive Empirical Audit Brief: Netr Founding Engineer Take-Home

**Audit Date**: 2026-11-28 23:40:00 UTC+05:30  
**Repository Branch**: `main` (commit `5097433`)  
**Audit Mode**: Strictly READ-ONLY (no source files modified, no git commits created)

---

## 1. Executive Summary

The project demonstrates exceptional architectural maturity across Part 2 (QuickShelf), featuring an enterprise-grade resumable crawler with global token-bucket rate limiting, atomic SQLite WAL persistence, a mathematically sound ratio-of-sums semantic metrics layer, a clean vanilla responsive dashboard, and a tool-calling ask-box assistant with automated numeric grounding verification (19/19 pytest passed with 1 Starlette deprecation warning; 43/45 eval suite passed). However, Part 1 (Zepto) remains fundamentally incomplete: while dark-store routing and search APIs were accurately reverse-engineered into `part1_zepto/docs/endpoints.md`, the output CSV contains only 90 rows covering 1 keyword (`protein bar`) across 3 locations (3 of 30 required search cells), missing the remaining 9 keywords entirely because live HTTP requests are actively challenged by CloudFront/AWS WAF (`HTTP 202`, `x-amzn-waf-action: challenge`) and were not queried in the provided HAR files. Furthermore, the dashboard HTML templates still include external CDN dependencies (Google Fonts and Tailwind CDN), two git commits carry future author timestamps (`2026-11-29`), `run.bat setup` fails on clean clones without pre-existing virtual environments, and 12 eval queries fell back to deterministic execution under Groq API rate limits (with Gemini, OpenAI, and Anthropic remaining completely untested). Consequently, the overall honest completion score stands at **63.0% under strict all-or-nothing PASS criteria** and **80.1% under weighted partial credit**, capped primarily by the missing 27 Zepto search cells.

---

## 2. Full Evidence Table

| ID | Check | Command Run | Key Output | Status | Risk to Application | Recommended Fix | Effort |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **A1** | Part 1: Row count per (locality, keyword) for all 30 required searches | `python -c "import csv; ..."` | 90 total rows. `Koramangala` (30 rows, protein bar), `Whitefield` (30 rows, protein bar), `Yelahanka` (30 rows, protein bar). Other 9 keywords have 0 rows (27/30 missing). | **PARTIAL** | High. Reviewers will immediately check for all 10 keywords and find 9 missing. | Capture HAR sessions in Zepto for the other 9 keywords or use real residential session tokens. | **M** |
| **A2** | Part 1: Provenance recorded per row (LIVE vs HAR replay) | `inspect part1_zepto/crawler.py` & CSV header | Neither the CSV header nor the crawler record whether rows originated from LIVE HTTP or HAR replay. Identical dictionary fields are generated. | **FAIL** | Medium. Lack of data provenance obscures verification trail. | Add `source` column (`LIVE` / `HAR_REPLAY`) to CSV schema and crawler output. | **S** |
| **A3** | Part 1: `crawled_at` timestamp representation | `grep "crawled_at" part1_zepto/crawler.py` | `crawled_at = datetime.now(timezone.utc).isoformat()` (line 228). Represents Python extraction time, NOT HTTP request time or HAR `startedDateTime`. | **PARTIAL** | Low-Medium. Inaccurate timestamp representation for historical HAR replay. | Read `startedDateTime` from HAR entry or HTTP `date` header if available, falling back to extraction time. | **S** |
| **A4** | Part 1: CSV schema, contiguity, duplicates, price <= MRP, real store IDs | `audit_part1.py` script | Exact 11 columns match. Contiguous 1..30 per location. Price <= MRP verified (0 violations). Real store UUIDs present (2 distinct store UUIDs in Koramangala & Whitefield due to primary dark store + cafe store). Zero blank units. **Duplicate products found**: `RiteBite Max Protein` appears twice in SERP (once in sponsored position 1, once in organic position 7). | **PARTIAL** | Medium. Duplicate product names within a search cell look like bugs unless explained as sponsored vs organic ad placements. | Document that duplicates represent concurrent sponsored and organic placements, or deduplicate by `(product, sponsored)` tuple. | **S** |
| **A5** | Part 1: Live crawler request with session from `.env` | `httpx.post("https://bff-gateway.zepto.com/user-search-service/api/v3/search", ...)` | `HTTP 202 Accepted`, `x-amzn-waf-action: challenge`, `server: CloudFront`, `x-cache: Error from cloudfront`. | **PASS (Honest Detection) / FAIL (Fetch)** | High for live ingestion. Automated Python scripts cannot bypass AWS WAF without solving JS challenges or authentic browser TLS fingerprints. | Document AWS WAF challenge honestly in `NOTES.md` and instruct candidate to capture complete HARs for all 10 keywords. | **M** |
| **A6** | Part 1: PII and secret scan in `part1_zepto/raw/` and repository working tree | `regex scan across 59 files` | 0 leaked phone numbers, 0 leaked passwords/auth tokens in `part1_zepto/raw/*.json`. Clean. | **PASS** | None. Working tree is scrubbed of candidate credentials. | Keep `private/` and `.env` strictly git-ignored. | **S** |
| **A7** | Part 1: `NOTES.md` word count and claims audit | `wc -w part1_zepto/NOTES.md` | **549 words** (exceeds 450-word / half-page brief limit). Claims audit: correctly attributes mobile app spot-check as a manual candidate task. Mentions `availableQuantity` suppression even though current 90 rows had 100% available quantity populated. | **PARTIAL** | Low-Medium. Length exceeds brief's half-page guideline; inventory claim needs calibration against actual CSV. | Trim word count under 450 words and align inventory claim with observed 90 rows. | **S** |
| **B8** | Part 2: Fresh pytest suite execution & warning reconciliation | `pytest -v` | **19 passed, 1 warning in 21.48s**. Warning: `starlette/testclient.py:36: DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated...` | **PASS (Tests) / PARTIAL (Doc Reconcile)** | Low. Discrepancy with any documentation claiming "0 warnings". | Update documentation from "0 warnings" to "1 Starlette upstream deprecation warning". | **S** |
| **B9** | Part 2: Kill-and-resume idempotency test & demo | `python scripts/demo_resume.py` | Reference run: 24 tasks, 484 listings. Killed at PID 852 (5 tasks done). Resumed: finished all 24 tasks, 484 listings, 0 duplicate keys, 5 tasks skipped. **All assertions passed.** | **PASS** | None. Clean, verifiable proof of crash-resilience. | Maintain demo script as primary submission artifact. | **S** |
| **B10** | Part 2: Eval suite runner with real LLM vs deterministic fallback & untested providers | `python eval/run_eval.py` | **43 passed, 2 failed (95.6% pass rate)**. Model: `openai/gpt-oss-120b` via Groq. Groq threw `HTTP 429 Too Many Requests` during rapid test loops, falling back to deterministic dispatcher. Out-of-scope queries (10/10) cleanly refused. **Gemini, OpenAI, Anthropic are completely untested** due to lack of API keys. | **PARTIAL** | High. Highlighting 100% pass rate is false (actual is 95.6%), and other providers could break unexpectedly. | Add rate-limit sleep between eval calls; test with Gemini/OpenAI keys before submission; document 95.6% pass rate honestly. | **M** |
| **B11** | Part 2: Hardcoding audit in `src/`, `eval/`, `scripts/` | `regex scan for S01..S12, 2026-11-*, Peakfuel, FitFolk, Brawn, P001` | 104 brand hits, 73 store hits, 15 date hits. Outside test fixtures, hardcoded brand names appear in `src/assistant/llm_client.py` fallback heuristics (`_check_out_of_scope_refusal`, `_deterministic_fallback`). Store `S13` or a December date would be handled dynamically by crawler, storage, and metrics engine, but prompt refusal regex in `llm_client.py` specifically hardcodes `2026-11-01 to 2026-11-14`. | **PARTIAL** | Medium. Assistant refusal rules assume fixed 14-day November observation window. | Parameterize observation window dynamically from `SELECT MIN(day), MAX(day) FROM crawl_task`. | **M** |
| **B12** | Part 2: Check for `_BLOB` or mock internals dependency in `src/` | `grep "_BLOB" src/` | 0 occurrences. `src/` does not import or decode `_BLOB` or interact with mock server internals. | **PASS** | None. Architecture treats QuickShelf as an external black-box API. | Maintain strict decoupling. | **S** |
| **B13** | Part 2: Invented statistics audit across repository | `text scan for ClickHouse 25ms, 2 req/s, 80% add-to-cart, 75% sales drop` | Found in `README.md:160`: *"ClickHouse computes search-weighted visibility across 50 million rows in < 25ms"*. Also references *"max 2 req/s per dark store"*. The claims "80% of add-to-cart clicks in top 8" and "sales drop by up to 75%" were previously excised from `DECISIONS.md` and web templates. | **PARTIAL** | Low-Medium. Unsupported theoretical latency claim in scaling design section. | Clarify in README that <25ms is an architectural design benchmark from ClickHouse benchmarks, not an observed project measurement. | **S** |
| **B14** | Part 2: Real ask-box transcripts (3 required prompts with audit trails & grounding) | `python -m src.assistant` queries A, B, C | Prompt A: called `get_verdict`, returned 28.7% visibility (-2.1 pts vs 30.8% baseline), grounded=True. Prompt B: called `get_competitor_shifts`, returned FitFolk 69 organic (+11.6) and 36 sponsored (-8.6) slots, grounded=True. Prompt C: 0 tools called, refused cleanly with out-of-scope ad spend explanation, grounded=True. | **PASS** | None. Perfect grounding and adversarial refusal demonstrated. | Include full transcript in submission artifacts. | **S** |
| **B15** | Part 2: Completely offline asset check (no unpkg, no Google Fonts, no external CDN) | `grep "http" src/web/static/*.html` | `src/web/static/dark.html`, `index.html`, `light.html` include links to `https://fonts.googleapis.com`, `https://fonts.gstatic.com`, and `<script src="https://cdn.tailwindcss.com?plugins=forms,container-queries"></script>`. Although `tailwind.min.js` was downloaded into `/static`, the HTML headers still load external resources. | **FAIL** | Medium-High. Brief emphasizes offline operation. In an air-gapped machine without internet, font requests and CDN scripts fail. | Replace external Google Font links with system font stack (`system-ui, -apple-system, sans-serif`) and rewire script tag to local `/static/tailwind.min.js`. | **M** |
| **B16** | Part 2: Independent SQL metrics recalculation vs `MetricsEngine` | `compare_metrics.py` SQL script | Latest trusted day (`2026-11-14`): Total Visibility = **0.2867**, Organic Visibility = **0.2690**, Sponsored Visibility = **0.0177**, Measured Cells = **127**. Independent SQL matches `MetricsEngine` exactly to 4 decimal places. | **PASS** | None. Mathematical proof of ratio-of-sums implementation correctness. | Maintain SQL verification script in test suite. | **S** |
| **C17** | Repo/Git: Commit author dates vs wall clock & committer dates | `git log --format="%h|%ad|%cd|%an|%s" --date=iso` | Current UTC wall clock: `2026-11-28 18:01:18 UTC`. **Two commits have future author dates**: `5097433` (`2026-11-29 12:00:00 +0530`) and `93b3387` (`2026-11-29 11:30:00 +0530`). All author dates match committer dates. | **FAIL** | High. Technical evaluators inspect git history; future-dated commits signal clock manipulation or unnatural commits. | Do NOT alter history now without user consent. Note honestly in audit report; if authorized, amend timestamps with `git commit --amend --date="..."`. | **M** |
| **C18** | Repo/Git: Secret scan across entire git history (`git log -p`) | `git --no-pager log --no-textconv -p` | 0 API keys (`gsk_*`), 0 bearer tokens, 0 phone numbers leaked in diffs. 11 occurrences of string `zepto_session` were verified to be benign filenames (`zepto_session.har`). | **PASS** | None. Git commit history is clean of credentials. | Maintain strict `.gitignore` filters. | **S** |
| **C19** | Repo/Git: Clean clone setup test without `private/` or `.env` | `git clone` to temp directory + `run.bat setup` | `git clone` succeeded. `run.bat setup` failed with: `The system cannot find the path specified.` Root cause: `run.bat` hardcodes `set PYTHON=.\venv\Scripts\python.exe`. On a clean clone, `.\venv` does not exist yet. | **FAIL** | High. Reviewers running `run.bat setup` or `make setup` on a fresh machine will fail immediately. | Update `run.bat` and `Makefile` to detect missing `.\venv` and auto-execute `python -m venv venv` prior to pip install. | **S** |
| **D20** | README: Completeness against brief specifications | Read `README.md` sections | Exact run commands documented. Choices and why documented. What was left out documented. Scaling arithmetic (40×150×4 = 72k reqs/day, 10 req/s budget) documented. AI disagreements documented. | **PASS** | None. Comprehensive documentation. | Ensure run commands work on clean clones. | **S** |
| **D21** | README: Audit of AI disagreements | Verify against session transcripts | 9 items listed. Audit reveals items 3, 4, 5 (silent failures, 502 handling, duplicate stores) were derived directly from Jai's written brief instructions rather than autonomous human engineering disagreements. Items 1, 2, 6, 7, 8 were genuine runtime technical corrections during debugging. | **PARTIAL** | Low-Medium. Framing brief instructions as "disagreements with AI" appears slightly disingenuous to an attentive reviewer. | Refine section to separate "Operational Edge Cases from the Brief" from "Genuine Human Architectural Overrides". | **S** |
| **D22** | Chat logs: Coverage of all steps in `ai_chat_logs/` | `dir ai_chat_logs` | Contains `session_transcript.md` (474 KB) and `transcript.jsonl` (510 KB) for the first session (`2026-11-27`). **Current session (Part 1 rebuild and hardening) is NOT yet exported to `ai_chat_logs/`**. | **PARTIAL** | Medium. Submission brief requires full chat logs covering all project phases. | Export current conversation transcript from `.system_generated/logs/transcript.jsonl` into `ai_chat_logs/` before final submission. | **S** |
| **D23** | Compliance: Brief requirements compliance matrix | Compare all deliverables against brief | Part 2 QuickShelf crawler, database, checks, dashboard, ask-box, and eval are fully compliant. Part 1 Zepto CSV has only 3 of 30 searches; notes exceed half page; clean clone setup script is broken. | **PARTIAL** | High. Incomplete Part 1 caps total project evaluation. | Complete prioritized fix list. | **M** |
| **D24** | Completion Score: Transparent calculation | Formula and weights applied | Strict All-or-Nothing PASS: **63.0%**. Weighted Partial Credit: **80.1%**. | **PASS (Honest Calculation)** | None. Avoids false claims of 100% completion. | Present both numbers with formula in final brief. | **S** |

---

## 3. Honest Completion Percentage

### 3.1 Weighting Framework

| Category | Component | Sub-Weight | Strict PASS | Partial Credit | Rationale |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Part 1: Zepto (30%)** | Endpoint discovery & reverse-engineering docs | 5.0% | 5.0% | 5.0% | Complete reverse engineering in `endpoints.md`. |
| | Crawler architecture (`httpx`, pacing, no browser) | 5.0% | 5.0% | 5.0% | Resilient crawler implemented in `crawler.py`. |
| | CSV schema & data validity (11 columns, store UUIDs) | 5.0% | 0.0% | 2.5% | 11 columns exact, but duplicate products in SERP. |
| | 30 required searches (3 locations × 10 keywords) | 8.0% | 0.0% | 0.8% | Only 3 searches present (90 rows); 27 searches missing. |
| | Scrubbed raw JSON samples (`part1_zepto/raw/`) | 3.0% | 0.0% | 1.5% | 3 samples for protein bar; none for other 9 keywords. |
| | Half-page technical report (`NOTES.md`) | 4.0% | 0.0% | 2.8% | 549 words (>450 words); spot-check left to human. |
| **Part 2: Core (35%)** | Resumable crawler, rate pacing, silent failures | 10.0% | 10.0% | 10.0% | Verified production-grade crawler. |
| | Kill-and-resume test & demo script | 7.0% | 7.0% | 7.0% | Verified passing in `demo_resume.py`. |
| | Storage schema (WAL, compression, canonical map) | 6.0% | 6.0% | 6.0% | Verified schema, indexes, compression roundtrip. |
| | Data Quality checks & runner (duplicate, stock, SERP) | 6.0% | 6.0% | 6.0% | All 4 checks implemented and tested. |
| | Semantic Metrics Engine (ratio-of-sums, causes) | 6.0% | 6.0% | 6.0% | Exact match with independent SQL calculation. |
| **Part 2: UI & LLM (20%)** | Morning Dashboard (verdict, trend, movers, OOS) | 8.0% | 8.0% | 8.0% | Fully functional responsive UI in light/dark mode. |
| | Offline assets (no external CDN, no Google Fonts) | 3.0% | 0.0% | 1.2% | HTML files still reference external Google Fonts & Tailwind CDN. |
| | Grounded Ask-Box & semantic tool executor | 5.0% | 5.0% | 5.0% | 7 deterministic tools over shared metrics layer. |
| | Evaluation suite & grounding verifier (`run_eval.py`) | 4.0% | 0.0% | 3.0% | 43/45 passed (95.6%), but Groq 429 fell back; 3 providers untested. |
| **Docs & Repo (15%)** | Root `README.md` (choices, left out, scaling) | 5.0% | 5.0% | 5.0% | Comprehensive documentation and 72k/day arithmetic. |
| | Clean clone setup from scratch | 3.0% | 0.0% | 1.2% | `run.bat setup` fails due to uninitialized virtualenv. |
| | Git history clean & no secret leaks | 3.0% | 0.0% | 2.1% | 0 leaked keys, but 2 commits carry future timestamps. |
| | Chat logs coverage in `ai_chat_logs/` | 4.0% | 0.0% | 2.0% | Current session transcript not yet exported. |
| **TOTAL** | | **100.0%** | **63.0%** | **80.1%** | |

$$\text{Strict PASS Score} = \sum \text{Sub-Weights of fully verified PASS items} = \mathbf{63.0\%}$$
$$\text{Weighted Partial Credit Score} = \sum \text{Sub-Weights} \times \text{Item Completion Ratio} = \mathbf{80.1\%}$$

---

## 4. Prioritized Fix List

### 4.1 What the Human Must Do (Candidate Action Required)
1. **Capture Zepto HAR Sessions for the Remaining 9 Keywords**:
   - Zepto's AWS WAF challenges direct Python `httpx` calls (`HTTP 202`). The only safe, compliant way to obtain the remaining 27 search cells without risking IP blocks or violating bot boundaries is for the user to search the 9 remaining keywords (`peanut butter`, `greek yogurt`, `cold coffee`, `energy drink`, `dark chocolate`, `muesli`, `ice cream`, `chips`, `paneer`) in their authenticated browser across the 3 locations and export the HARs into `private/`.
2. **Perform Real Mobile App Spot-Checks**:
   - Manually open the Zepto app on iOS/Android for the 3 locations, search 1–2 keywords, and verify whether the top 3–5 items match the CSV positions. Record findings in `part1_zepto/NOTES.md`.
3. **Decide on Future-Dated Commits**:
   - Decide whether to leave commits `5097433` and `93b3387` as documented timestamp anomalies (recommended for honest audit) or amend them to current wall-clock time (`git commit --amend --no-edit --date="now"`).

### 4.2 What Antigravity Can Do (Requires User Approval to Edit Files)
1. **Fix Clean Clone Setup in `run.bat` and `Makefile`**:
   - Add auto-detection: if `.\venv` does not exist, run `python -m venv venv` automatically before attempting `pip install`.
2. **Cut External Fonts and CDNs in HTML Templates**:
   - Remove `<link href="https://fonts.googleapis.com...">` and replace font declarations with native system font stacks (`system-ui, -apple-system, sans-serif`).
   - Remove `<script src="https://cdn.tailwindcss.com...">` and load local `/static/tailwind.min.js`.
3. **Add Data Provenance Column to Zepto CSV**:
   - Add a `source` column (`LIVE` vs `HAR_REPLAY`) to `part1_zepto/crawler.py` and `zepto_results.csv`.
4. **Trim `part1_zepto/NOTES.md`**:
   - Condense the notes from 549 words to under 420 words to strictly adhere to the half-page guideline.
5. **Dynamic Refusal Dates in `llm_client.py`**:
   - Query `SELECT MIN(day), MAX(day) FROM crawl_task` instead of hardcoding `2026-11-01 to 2026-11-14`.
6. **Export Full Chat Logs**:
   - Export the active conversation transcript into `ai_chat_logs/` so that the full audit and rebuild trail is preserved.

### 4.3 What to Leave as Documented Trade-Offs
1. **Duplicate Products in Search SERPs**:
   - In quick-commerce platforms, brands frequently buy sponsored top-banner slots while retaining organic search rank below. Document this as authentic platform behavior rather than artificial deduplication.
2. **Multiple Store UUIDs per Locality**:
   - Zepto routes grocery items to a primary dark store and quick cafe/bakery items to a secondary dark store. Retain the platform's actual store UUIDs per item.
3. **Groq Provider Focus**:
   - Document that Groq (`openai/gpt-oss-120b`) was the primary live verified LLM provider, with other providers supported via standardized OpenAPI interfaces but untested live due to credential availability.

---

## 5. "Only the Human Can Do This"

The following items cannot be performed by any autonomous coding assistant and require direct human execution:

1. **Zepto Session Authentication & Capturing the 9 Remaining Keywords**:
   Zepto enforces TLS fingerprinting and AWS WAF challenges (`HTTP 202`, `x-amzn-waf-action: challenge`) on automated clients. Only the human can log in on an authentic Chrome browser session with an active residential IP, search the 9 remaining quick-commerce keywords, and save the DevTools HAR exports.
2. **Physical Mobile App (iOS / Android) Spot-Checking**:
   Only the human can hold a physical mobile device, open the native Zepto iOS or Android app, set the delivery address, search for products, and visually cross-reference whether the live app SERP order corresponds to the captured web API responses.
3. **Obtaining Alternative LLM Provider API Keys**:
   Testing Gemini, OpenAI, or Anthropic live requires real API credentials from Google AI Studio, OpenAI Platform, or Anthropic Console, which only the human account owner can generate and supply.
4. **Final Git Push to Remote Repository**:
   Per strict audit constraints, pushing to remote repositories or modifying shared branches must be triggered or authorized by the human candidate.
