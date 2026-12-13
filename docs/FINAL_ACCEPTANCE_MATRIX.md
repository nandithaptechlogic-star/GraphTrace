# CogniVex — Final Independent Acceptance Matrix

**Audit Date:** 2026-12-13  
**Rule Applied:** Zero self-promotion; no fabricated passes; no numeric score assigned unless strictly tied to explicit evidence.

---

## 1. Verified **PASS**

| Audit Area | Requirement / Check | Exact Evidence & Observed Command / Result | Relevant Source Files |
|---|---|---|---|
| **Build & Backend Suite** | Unmodified backend regression suite | `cd backend && python -m pytest -v` -> **`23 passed, 2 warnings in 319.74s`** | `backend/tests/test_day2..test_stage4_5*.py` |
| **Frontend Build** | Production TypeScript + Vite compilation | `cd frontend && npm.cmd run build` -> Exit `0` (`9.62s`, `dist/` emitted) | `frontend/package.json`, `frontend/src/*` |
| **COBOL AST & Copybooks** | Divisions, sections/paragraphs (`cobolKind`), `01`–`88` hierarchy, `CALL`, `PERFORM`, `READ`/`WRITE`/`REWRITE`, `COPY`, `IF`/`EVALUATE`, malformed rejection | ProLeap JAR CLI (`ACCTMGR.cbl` JSON) + Neo4j queries (`12 Section`, `12 Paragraph`, `145 Variable`, `0` orphans, `10 BusinessRule`, `5 INCLUDES`) + `test_day2_ingestion.py` | `CobolAstExporter.java`, `parser_service.py`, `graph_ingestor.py` |
| **SQL DDL & `EXEC SQL`** | `Table`, `Column`, PK, FK `REFERENCES`, Index, `View`, `StoredProcedure`, COBOL `EXEC SQL` linkage | `test_stage4_5_ingestion.py` + Neo4j queries (`3 Table`, `14 Column`, `2 REFERENCES`, `1 View`, `1 StoredProcedure`, `cobol_exec_sql` `READS` `CUSTOMER_TBL`) | `sql_parser.py`, `sql_ingestor.py`, `samples/BANKING_SCHEMA.sql` |
| **6-Level Abstraction & Nav** | Enterprise -> System -> Program -> Section -> Paragraph -> Variable + Search + Filters + Lazy Expand + Reset | `test_day3_graph_api.py` + Browser (`1440x900`: `6n/5e -> 19n/24e -> 23n/29e -> 29n/24e -> 39n/31e -> 80n/96e`; `AUDITLOG` expand `36->86`; `Reset`) | `queries.py`, `App.tsx`, `SidebarControls.tsx`, `GraphCanvas.tsx` |
| **Impact Analysis** | Upstream, downstream, direct/indirect counts, cycles, disclaimer, high-fanout truncation | `test_day5_impact.py` + Browser (`AUDITLOG`: 20 direct, 15 indirect) + `HUB_TEST` (`560` edges -> `truncated=True`, `directCount=199`) | `impact.py`, `api/impact.py`, `RightInspector.tsx` |
| **Scale Benchmarks** | Uncached Cold vs Warm Neo4j/API latencies (`217`–`10,006` nodes) + 10k Browser UX | Independent script (`10,006n / 17,750e`: `ov_cold=26.45ms`, `ov_warm=4.87ms`, `ov_p2=23.51ms`, `42,910B`, `impact=38.52ms`) + Browser 10k test (`570ms` load, `Next`/`Prev` OK, `0` errors) | `graph_ingestor.py`, `queries.py`, `impact.py`, `GraphCanvas.tsx` |
| **UI Themes & Responsive** | Dark/Light toggle, `localStorage` persistence, `1440x900` / `1024x768` / `390x844`, modals, `0` console errors | Browser E2E checks (`f083edd9`, `1b588851`) + reload test + `file:///bad` readable error banner | `index.html`, `index.css`, `App.tsx`, `IngestModal.tsx` |
| **ZIP / Folder Security** | ZIP-slip `../` rejection, symlink `0120000` rejection, corrupt ZIP, nested duplicate filenames, temp cleanup (`0` leaks), `READ_ACCESS` DB block | `test_stage4_5_ingestion.py` + `test_day6_security_and_integration.py` + Audit 6 probes (`400` symlink/slip, `0` leaked dirs) | `project_ingestor.py`, `api/ingest.py`, `neo4j_client.py`, `security.py` |

---

## 2. Verified **PARTIAL**

| Audit Area | Item | Verified Working Scope | Verified Limitation / Gap |
|---|---|---|---|
| **Audit 2 (COBOL)** | Line numbers & Conditions | Accurate AST extraction and raw line numbers on copybook-free files | Preprocessed `COPY` line shift (`ACCTMGR.cbl` lines `62->107`); no whitespace in `BusinessRule.condition` (`ctx.getText()`); dynamic `CALL WS-TARGET` creates static `referenced_external` Program |
| **Audit 3 (SQL DDL)** | Multi-schema & Stored Procedures | Parses `BANKING_SCHEMA.sql` objects cleanly | Table IDs drop schema prefix (`.split(".")[-1]`); `CREATE PROCEDURE` stops on nested `END;` |
| **Audit 4 (AI)** | Combined intents, Overview citations & UI transparency | 12/14 queries routed & grounded accurately (`12.19s`–`15.52s` live Ollama, `60.34s` safe fallback) | `"call and read"` drops `CALL` due to keyword order; `LANDSCAPE_OVERVIEW` citations empty (`"program"` vs `"programId"`); `RightInspector` hides `providerUsed` |
| **Audit 6 (Security)** | ZIP memory limits & GitHub PAT handling | Blocks SSRF, `shell=False`, redacts token in errors | Spoofed ZIP `file_size` not streamed cleanly (`src.read()`); PAT placed on `git clone` CLI arg (`clone_url`) |
| **Audit 7 (UI/UX)** | Graph SVG Export & AI Selection Sync | PNG (`1.73 MB`), JSON, CSV, SVG handlers work cleanly | SVG exporter ignores `:parent` grouping boxes; `handleAskAi` sets `selectedId` without refreshing `details`; `RightInspector` ignores `impactData.truncated` |
| **Audit 8 (Local Setup)** | Windows 11 Reproducibility | `start-local.ps1`, ProLeap JAR, Neo4j, FastAPI health verified | Clean-room provision from bare Windows 11 VM without `.local-services` caches not executed |

---

## 3. Verified **FAIL**

| Audit Area | Item | Observed Evidence | Impact |
|---|---|---|---|
| **Audit 1 / Delivery** | **Live Public Cloud Deployment** | Cloud hosting manifests exist (`infra/*`, `frontend/vercel.json`), but no live public deployment URL exists or runs independently | Public access cannot be demonstrated without external Neo4j AuraDB + hosting credentials |
| **Audit 8 (Testing)** | **Automated Frontend Regression Tests** | Directory listing of `frontend/` confirms zero Vitest, Jest, or Playwright automated test suites | UI regressions are only caught via `tsc -b` + manual/subagent browser runs |

---

## 4. **NOT VERIFIED**

| Audit Area | Item | Exact Reason Not Verified |
|---|---|---|
| **Audit 5 (Scale)** | Chrome client JS heap size (`window.performance.memory`) | Browser sandbox prohibits arbitrary `eval` access to `performance.memory` |
| **Audit 6 (GitHub)** | Live remote GitHub repository `git clone` (public & private PAT) | Only invalid URL rejection, branch checks, and PAT redaction were tested locally; live remote `github.com` clone was not executed |
| **Audit 7 (Export)** | Byte-level disk inspection of downloaded `.json`, `.csv`, `.svg` files | Browser sandbox confirmed `PNG` bytes (`1,732,300 B`) and clean button execution (`0` errors), while sandbox rules blocked reading exported `.svg`/data downloads from disk |
| **Audit 4 (Hosted AI)** | Live hosted `GeminiProvider` / `OpenAICompatibleProvider` calls | No external API keys (`GEMINI_API_KEY` / `HOSTED_AI_API_KEY`) configured in environment |

---

## Post-Remediation Acceptance Status

*(No numerical project score assigned, per remediation specification.)*

| Capability Area | Pre-Remediation Status | Post-Remediation Status | Supporting Verification Evidence |
|---|---|---|---|
| **Priority 1 — Security (GitHub Auth & Malicious ZIPs)** | **PARTIAL / FAIL** | **PASS** *(Private live remote PAT remains **NOT VERIFIED**)* | `project_ingestor.py` temporary `0o600` credential helper + scrubbed errors; streamed `65536`-byte ZIP extraction + 25 MB streamed upload limit; `test_security_malicious_zips_and_cleanup` & `test_security_github_credential_store_and_timeout_cleanup` pass. `GraphCanvas.tsx` `csvCell` formula neutralization added. |
| **Priority 2 — COBOL Semantic Correctness** | **PARTIAL** | **PASS** | `CobolAstExporter.java` recursive copybook line map (`startLine` + `expandedStartLine` + `provenanceStatus`), `CharStream.getText(Interval)` condition spacing, `DynamicCallTarget` (`DYNAMIC_CALLS`), ordered `PERFORM A THRU B` ranges; live Neo4j `ACCTMGR` verified + `test_cobol_semantic_provenance_conditions_dynamic_call_and_perform_thru` passes. |
| **Priority 3 — SQL Schema Correctness** | **PARTIAL** | **PASS** | Lexical SQL tokenizer + block-depth statement splitter (`sql_parser.py`), `SCHEMA.OBJECT` identity (`sql_ingestor.py`), `EXEC SQL` schema-qualified vs `AMBIGUOUS` routing (`graph_ingestor.py`); `test_sql_multi_schema_nested_procedure_and_qualified_exec_sql` passes. |
| **Priority 4 — AI Query Routing, Citations & Provider Visibility** | **PARTIAL** | **PASS** *(Hosted external APIs remain **NOT VERIFIED**)* | Combined facet routing (`PROGRAM_CAPABILITIES_AND_DEPENDENCIES`), fixed `LANDSCAPE_OVERVIEW` `programId` citations, qualified SQL resolution in `_resolve_entities`, visible `Provider:` badge + label in `RightInspector.tsx`; `test_priority4_combined_call_and_read_and_landscape_citations` passes + live browser verified (`ollama:qwen2.5-coder:7b`). |
| **Priority 5 — UI State Synchronization & Exports** | **PARTIAL** | **PASS** | AI resolution syncs `Details` inspector (`App.tsx`), monotonic async race guards, `[data-testid="impact-truncated-banner"]` (`RightInspector.tsx`), compound `:parent` group rectangles in SVG export (`exportSvg.ts` / `GraphCanvas.tsx`); Vitest (`8/8`) + `vite build` + Desktop/Tablet/Mobile browser checks (`0` console errors). |
| **Priority 6 — Scale Non-Regression (500–10,000 nodes)** | **PASS** | **PASS** *(Client-side compound grouping remains **PARTIAL** on single page)* | Re-verified 501–10,000 nodes on live Neo4j: `67.6ms` Cold / `10.6ms` Warm overview at 10k nodes (`47,694 B`, `truncated: true`), clean 217-node / 452-edge banking baseline restored. |
| **Priority 7 — Automated Frontend & Backend Regressions** | **PARTIAL** | **PASS** | `pytest tests -v`: **`29/29 passed`**; Vitest: **`9/9 passed`**; `tsc -b && vite build` clean. |
| **Stage 2–4 Hardening — Multi-Page Grouping, Custom Snippets & Live Public GitHub** | **PARTIAL** | **PASS** *(Private live remote PAT & external cloud LLM APIs remain **NOT VERIFIED**)* | Server-side cross-page clustering (`GET /api/graph/groups`), `Cluster Map` supernode view, `Focus System` (`system_id` overview filter), `Expand More (+50)`, `systemName` + bounded source `snippet` persistence for custom ZIP/Folder/GitHub uploads, local-first duplicate copybook resolution, live HTTPS clone (`jiuweigui/cobol`, `octocat/Hello-World`), and 11-question AI matrix (`"Give me an overview of the enterprise application."`, `"Which programs include LOANCOPY?"`) verified live. |

---

## PS-1 & Proposal PPT Requirement Traceability

| Official PS-1 Screenshot | Proposal PPT (`CODERED26_Knowledge_Graph_Explorer.pptx`) | CogniVex Implementation | Verification & Current Status |
|---|---|---|---|
| **01 Clear, interactive graph views** | Slide 3 (`01 Interactive Graph`), Slide 4 (`React + TypeScript + Cytoscape.js`) | `GraphCanvas.tsx`, bounded pagination (`80..140` nodes/page), zoom/pan/fit, Dagre/COSE/Concentric | **PASS** (`9/9` Vitest, `vite build`, live Chromium at 217 & 10,000 nodes) |
| **02 Natural-language exploration** | Slide 2 (`Our Solution`), Slide 3 (`02 Natural-Language Query`) | `ai/pipeline.py`, `api/ai.py`, `RightInspector.tsx`, 11 approved templates | **PASS** (`test_day4_ai_pipeline.py`, 11/11 live matrix; hosted APIs **NOT VERIFIED**) |
| **03 Multiple abstraction levels** | Slide 3 (`04 Multi-Level Exploration`), Slide 5 (`architecture down to variables`) | `ABSTRACTION_LEVELS` (`enterprise` -> `system` -> `program` -> `section` -> `paragraph` -> `variable`) | **PASS** (`test_day3_graph_api.py`, live browser walkthrough) |
| **04 Smart graph navigation** | Slide 3 (`05 Smart Search & Filters`), Slide 4 (`lazy expansion, depth limits, caching`) | `search_entities`, chip filters, `Focus System`/`Program`, `GET /api/graph/groups`, `Cluster Map`, `Expand More (+50)` | **PASS** (`test_stage3_server_clusters_and_system_filter`, live browser verified) |
| **05 AI-powered insights** | Slide 3 (`06 AI Explanations`), Slide 4 (`schema-aware + RBAC`), Slide 5 | Grounded evidence serialization + `Provider:` badge + deterministic fallback + mutation guard | **PASS** (`ollama:qwen2.5-coder:7b` + deterministic fallback verified) |
| **06 Visual impact analysis** | Slide 2 (`Developer`), Slide 3 (`07 Impact Analysis`), Slide 5 | `impact.py` BFS (1–5 hops, upstream/downstream/both, cycle detection, `truncated` banner, disclaimer) | **PASS** (`test_day5_impact.py`, live browser `ACCTMGR` / `AUDITLOG`) |
| **07 Live Neo4j integration** | Slide 3 (`03 Live Neo4j Integration`), Slide 4 & 6 (`Neo4j + Cypher`) | `neo4j_client.py` (`READ_ACCESS`/`WRITE_ACCESS`), 13 constraints, live connection modal, ProLeap + SQL DDL ingestion | **PASS** (`29/29` pytest, live Bolt `7687`, live `jiuweigui/cobol` GitHub clone + custom ZIP) |

---

## Final Complete Implementation, Remediation & Verification Acceptance (Parts A–H, 2026-12-13)

| Area | Criterion | Evidence | Status |
|---|---|---|---|
| **Part A (#1)** | Multi-project COBOL IDs, EXEC SQL & delete isolation | `test_phase1_cobol_project_isolation.py` (2/2) | **PASS** |
| **Part B (#2–#3)** | JWT RBAC (`viewer`/`operator`/`admin`), user CRUD & `cognivex_reader` read isolation | `test_rbac_and_security.py` (5/5), `App.test.tsx`, live browser | **PASS** |
| **Part C (#4–#8)** | Server filtering, keyset cursor pagination, full-text index (`cognivex_entity_ft`), whole-project grouping, Cytoscape theme stability, bounded async jobs (1,050-file ZIP) | `test_part_c_large_graph_and_jobs.py` (2/2), live browser | **PASS** |
| **Part D (#9–#13)** | TS Compiler API AST (`ts_ast_exporter.mjs`), `tree-sitter-rust`, Python alias resolution, `sqlglot` DDL (FK/view/CTE/trigger/pg_dump), COBOL dialect diagnostics | `test_part_d_semantic_parsers.py` (5/5), `test_stage4_5_ingestion.py` (7/7) | **PASS** |
| **Part E (#14–#17)** | Source-aware abstraction labels, dynamic AI prompt chips, file-picker alignment, Web Speech mic input | `App.test.tsx` (12/12), live browser | **PASS** |
| **Part F (#18–#19)** | Hybrid allowlisted intent planner, 25-row AI evidence disclosure, Ollama live/fallback, Gemini/OpenAI HTTP tests | `test_part_f_ai_providers.py` (2/2), `test_day4_ai_pipeline.py` (7/7) | **PASS** *(live hosted keys unset)* |
| **Part G–H** | Full backend `pytest` (`49/49`), Vitest (`14/14`), `tsc -b && vite build`, live Chromium Desktop (`1440×900`) / Tablet (`1024×768`) / Mobile (`390×844` after overflow fix) + Dark/Light + JSON/CSV/PNG/SVG exports | `task-2915` (`49/49`), `task-2932` (`14/14`), Chromium `0` console errors / `0` failed requests | **PASS** |
| **External Host Blockers** | Docker container build/up (`docker` missing); live Gemini/OpenAI API calls (keys unset); live private GitHub PAT clone (no PAT); Rust `cargo` cross-crate analysis (`cargo` missing) | Verified locally via config inspection & mocked tests where supported | **NOT VERIFIED / BLOCKED** |
