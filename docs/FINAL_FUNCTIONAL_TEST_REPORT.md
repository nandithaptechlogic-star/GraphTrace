# CogniVex — Final Functional Test Report

**Verification Scope:** Post-`d7a1431` Day 2–7 full verification and targeted remediations  
**Repository State Evaluated:** Working tree containing `d7a1431` plus Day 5 (`GraphCanvas.tsx`, `App.tsx`, `index.css`, `App.test.tsx`) and Day 6 (`project_ingestor.py`, `test_stage4_5_ingestion.py`) and Day 4 (`pipeline.py`, `test_day4_ai_pipeline.py`) fixes  

---

## 1. Automated Backend Suite (`pytest`)

- **Command:** `python -m pytest tests -v` (in `backend/`, with `JAVA_HOME` set to Eclipse Adoptium JDK 21 and live Neo4j 5.26.0 on `127.0.0.1:7687`)
- **Result:** **`30 passed, 2 warnings in 416.06s (0:06:56)`** — `0` failed, `0` skipped.

| Test Module | Tests | Covered Workflows | Outcome |
|---|---:|---|---|
| `tests/test_day2_ingestion.py` | 5 | Valid/malformed COBOL parsing, idempotent sample ingestion, cross-program call/file relationships, upload extension validation, copybook original line provenance, preserved rule whitespace, dynamic `CALL` isolation, `PERFORM THRU` ordered range | **5 PASS** |
| `tests/test_day3_graph_api.py` | 3 | Graph stats across 6 abstraction levels, search & neighbor expansion + source snippets, server-computed clusters & system filtering | **3 PASS** |
| `tests/test_day4_ai_pipeline.py` | 7 | Live Ollama grounded Q&A, business rules & file I/O templates, unsupported/ambiguous/missing entity guards, simulated AI provider failure deterministic fallback, copybook/SQL templates, combined `CALL`+`READ` routing, `"What systems and applications exist in this repository?"` landscape routing | **7 PASS** |
| `tests/test_day5_impact.py` | 4 | Upstream/downstream BFS (`RATECALC`), multi-path deduplication (`AUDITLOG`), cycle termination, missing entity `404` | **4 PASS** |
| `tests/test_day6_security_and_integration.py` | 4 | Read-session write-Cypher rejection, security headers & optional `X-Ingest-Key` guard, Neo4j disconnect handling (`503`), concurrent request & rate-limit behaviour | **4 PASS** |
| `tests/test_stage4_5_ingestion.py` | 7 | COBOL + SQL DDL schema/FK/view/procedure/`EXEC SQL` linking, safe ZIP extraction limits, multi-dir folder upload, GitHub URL SSRF/secret masking, malicious ZIP (ZIP-slip/symlink/bomb) rejection + cleanup, in-memory `GIT_CONFIG_COUNT` credential isolation (0 temp disk files), multi-schema SQL & qualified `EXEC SQL` | **7 PASS** |

---

## 2. Automated Frontend Suite (`Vitest`) & Production Build

- **Command:** `npm.cmd test && npm.cmd run build` (in `frontend/`)
- **Vitest Result:** **`Test Files 2 passed (2), Tests 11 passed (11)` in `3.45s`** (`src/__tests__/exportSvg.test.ts`: 2 tests, `src/__tests__/App.test.tsx`: 9 tests)
- **Vite / TypeScript Result:** `tsc -b && vite build` -> **`built in 6.48s`**, `0` TypeScript or bundler errors.
- **Verified UI Behaviors in Vitest:**
  1. SVG export emits compound `:parent` group containers alongside nodes/edges.
  2. Initial load renders graph nodes; Light/Dark theme persists via `localStorage`.
  3. Empty/no-match search displays clear status feedback (`"No entities matched..."`).
  4. `Reset` clears search, filters, selection, and grouping consistently.
  5. AI query selection synchronizes `RightInspector` entity details (`programId` / provenance).
  6. Top-level `impactData.truncated` triggers visible UI truncation notice.
  7. Node expansion reveals `[data-testid="collapse-expanded-btn"]` and clicking Collapse restores prior graph state cleanly.
  8. Tapping an edge displays `[data-testid="selected-edge-bar"]` with relationship type and file:line provenance.
  9. Unrestricted zoom controls increment past `300%` and decrement below `15%` cleanly (`[data-testid="zoom-percent"]`).

---

## 3. Live End-to-End Integration & Failure Probes

| Check / Script | Command / Endpoint | Observed Result | Status |
|---|---|---|---|
| Folder upload + nested copybook + `EXEC SQLIMS`/`CICS` + repeat idempotency | `verify_day2_3_4_6.py` (`POST /api/ingest/files`) | `HTTP 200`, nested vars `['INNER-FLAG', 'OUTER-AMT', 'OUTER-REC', 'WS-NEXT-PGM']` resolved, `EXEC SQLIMS` produced `0` false `Table` nodes, repeat stats identical (`14/22 == 14/22`) | **PASS** |
| Clean 217-node COBOL + SQL baseline | `POST /api/ingest/samples?include_schemas=true` | `217` nodes, `452` edges across `13` labels and `14` edge types | **PASS** |
| 1k / 5k / 10k Scale Benchmarks | `verify_day2_3_4_6.py` | Bounded `/overview` remained `20.1ms–100.4ms` (`<= 48 KB`) up to `10,001` nodes / `18,044` rels | **PASS** |
| 15-Question Live AI Matrix + `exist` Fix | `verify_day2_3_4_6.py` + `task-1764` live probe | Fixed `"What systems and applications exist..."` defect (`pipeline.py`); `15/15` queries return accurate grounded/guarded outcomes | **PASS** |
| HTTP Security & Invalid-Input Probes | `task-1764` + `SSRF` probe | `GET /api/health` -> `200` (`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`), invalid level -> `400`, missing node -> `404`, missing impact -> `404`, corrupt ZIP -> `400`, SSRF `169.254.169.254` & `file:///` -> `400`, nonexistent GitHub repo -> `400` | **PASS** |
| Full Cold-Start & Shutdown Verification | `stop-local.ps1` -> `start-local.ps1` -> verify -> `stop-local.ps1` (`task-1793`) | Direct `.\script.ps1` blocked under Restricted PowerShell policy (documented); `powershell -ExecutionPolicy Bypass -File .\start-local.ps1` booted all 3 services in `54.8s` (`217/452` baseline live), `stop-local.ps1` closed ports `5173`, `8000`, `7687` cleanly | **PASS** |
| Live Chromium Acceptance Verification | `browser` subagent (`inherit` model) at `http://127.0.0.1:5173/` (`1440x900`, `1024x768`, `390x844`) | `2%–1600%` zoom, wheel/pinch isolation (`scrollY=0`), edge bar + Source/Target nav, Collapse-after-neighbor fix + 2 idempotent cycles, Dark/Light reload persistence, all 6 levels, AI query, Impact, exports, modals; `0` console/page/HTTP>=400 errors (see [FINAL_LIVE_BROWSER_ACCEPTANCE.md](FINAL_LIVE_BROWSER_ACCEPTANCE.md)) | **PASS** |
