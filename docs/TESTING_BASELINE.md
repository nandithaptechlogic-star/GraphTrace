# CogniVex — Testing Baseline

**Audit Date:** 2026-12-13  
**Important Note:** These baselines reflect the **unmodified** application state observed during this audit.

---

## 1. Automated Test Suite Baseline (`backend/tests/`)

| Test File | Tests | Result | Runtime | What It Verifies | Gaps Not Covered |
|---|---|---|---|---|---|
| `tests/test_day2_ingestion.py` | 4 | **PASS** | — | ProLeap parsing, `MALFORMED.cbl` error, `SQLDIALECT.cbl` `EXEC SQL` flag, Neo4j idempotency, provenance | Large-repo batch ingestion, ZIP/GitHub/folder/SQL DDL (absent) |
| `tests/test_day3_graph_api.py` | 2 | **PASS** | — | Stats, 6 abstraction levels, search, expand, node details + snippets, `/api/graph/connection` | Pagination, large-node `>200` truncation behavior, external Neo4j schema |
| `tests/test_day4_ai_pipeline.py` | 4 | **PASS** | — | Live Ollama queries (`AUDITLOG`, `RATECALC`, `LOANLEDG.DAT`), `DELETE` rejection, `0100` ambiguity, fallback | Failed on the 3 extra Section-7 queries tested outside pytest (`main applications`, `ACCTMGR files`, `application structure`) |
| `tests/test_day5_impact.py` | 4 | **PASS** | — | Upstream/downstream (`RATECALC`), multi-path (`AUDITLOG`), synthetic cycle termination, `404` | Payload projection, hub >300 neighbor truncation |
| `tests/test_day6_security_and_integration.py` | 4 | **PASS** | — | `READ_ACCESS` write block, `X-Ingest-Key` `401`, disconnected Neo4j `DatabaseUnavailableError`, concurrency, `429` | Public container smoke test, frontend Vitest/Playwright suite (absent) |
| **Combined `python -m pytest -v`** | **18** | **18 PASS** | **303.61 s** | All 18 backend assertions pass | 0 automated frontend unit/E2E tests in repository |

---

## 2. Frontend Build Baseline

- **Command:** `npm.cmd run build` (`tsc -b && vite build`)
- **Result:** **PASS** — `1881` modules transformed, built `dist/` in `5.35 s` (`dist/assets/index-x1IU9e-N.js` `736.52 kB`).

---

## 3. Live End-to-End Browser & API Audit Baseline

### Browser UI Checks (`http://127.0.0.1:5173/`, `0` console errors, `38/38` HTTP `200`)
- `Neo4j Live` modal: **PASS** (showed `Connected`, `bolt`, `READ_ACCESS`, `8` constraints, `8` labels, `10` rel types).
- Levels 1–5 + `Group by System`: **PASS**.
- Level 6 (`Variable`) + `Group by Program`: **PARTIAL** (Dagre vertically clipped; compound boxes compressed/clipped off right edge).
- Empty search (`Find`) & Gibberish search (`ZZZ_NONEXISTENT_999`): **FAIL** (no feedback / blank canvas).
- Mobile responsive (`390x844`): **FAIL** (top bar NL input shrinks to ~18px; `Ingest COBOL` clips off right edge).
- Dark Theme & Graph Export: **NOT IMPLEMENTED**.

### Live 8-Question Natural-Language AI Probe (`task-455`)
1. `"What are the main applications in this repository?"` -> **FAIL** (`status=ambiguous`, matched `0000-*-MAIN` sections instead of `landscape_overview`).
2. `"Which programs depend on AUDITLOG?"` -> **PASS** (`43.84s`, `ollama:qwen2.5-coder:7b`).
3. `"What does ACCTMGR do?"` -> **PARTIAL** (`60.50s` Ollama timeout -> `deterministic-fallback`).
4. `"Which files does ACCTMGR read and write?"` -> **FAIL** (`0.02s`, `status=insufficient_evidence`).
5. `"What happens if RATECALC changes?"` -> **PARTIAL** (routed to `PROGRAM_SUMMARY`, `60.65s` timeout -> `deterministic-fallback`).
6. `"Which components are indirectly affected if AUDITLOG changes?"` -> **PARTIAL** (1-hop template instead of multi-hop impact, `60.49s` timeout -> `deterministic-fallback`).
7. `"Show the relationships of CUST-CREDIT-SCORE."` -> **PASS** (`43.79s`, `ollama:qwen2.5-coder:7b`).
8. `"Explain this application's structure."` -> **FAIL** (`0.04s`, `status=insufficient_evidence`).
