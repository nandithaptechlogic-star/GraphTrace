# CogniVex — Remediation Changelog

Pre-remediation Git baseline commit: `7732401` (`chore: pre-remediation checkpoint after Stage 8 independent audit`).

---

## Priority 1 — Security Remediation

1. **GitHub PAT Exposure in `git clone` Process Arguments**
   - **Files Modified:** `backend/app/ingestion/project_ingestor.py`
   - **Fix:** Replaced PAT-in-URL embedding (`https://<pat>@github.com/...`) with an ephemeral `0o600` credential store file configured via `-c credential.helper= -c credential.helper=store --file=... -c credential.interactive=never`, explicitly zeroed and deleted in `finally:` on success, error, cancellation, and timeout; rejected branch names starting with `-`; extended error redaction to cover URL-encoded PATs.
   - **Test Added:** `test_security_github_credential_store_and_timeout_cleanup` (`backend/tests/test_stage4_5_ingestion.py`).
   - **Result:** **PASS** (verified clean clone CLI args, scrubbed timeout/failure messages, and zero leftover credential files; live remote private GitHub repo clone remains **NOT VERIFIED** without external credentials).

2. **ZIP Decompression Limits Based on Untrusted Header Metadata**
   - **Files Modified:** `backend/app/ingestion/project_ingestor.py`, `backend/app/api/ingest.py`
   - **Fix:** Replaced pre-read metadata `file_size` reliance with actual streamed decompression (`STREAM_CHUNK_BYTES = 65536`) enforcing `MAX_SINGLE_EXTRACTED_FILE_BYTES` (5 MB) and cumulative `MAX_UNCOMPRESSED_BYTES` (50 MB) dynamically during stream reads; enforced streamed 25 MB archive limit in `/api/ingest/zip` upload handler before parsing.
   - **Test Added:** `test_security_malicious_zips_and_cleanup` (`backend/tests/test_stage4_5_ingestion.py`).
   - **Result:** **PASS** (spoofed-header zip bomb, `../../` traversal, symlink entry, corrupt ZIP, and staging cleanup verified).

3. **CSV Export Formula Prefix Neutralization**
   - **Files Modified:** `frontend/src/components/GraphCanvas.tsx`
   - **Fix:** Neutralized leading `=`, `+`, non-numeric `-`, `@`, `\t`, and `\r` characters with a leading `'` in `csvCell` prior to RFC-4180 CSV quoting.
   - **Result:** **PASS** (verified via build and frontend Vitest suite).

---

## Priority 2 — COBOL Semantic Correctness & Source Provenance

1. **Copybook Expansion Line-Number Shift**
   - **Files Modified:** `parser/src/main/java/com/cognivex/parser/CobolAstExporter.java`, `parser/target/cognivex-cobol-parser.jar`, `backend/app/ingestion/graph_ingestor.py`, `frontend/src/components/RightInspector.tsx`
   - **Fix:** Built recursive `buildSourceMap` alignment across original `.cbl` files and nested `.cpy` copybooks, recording original `sourceFile`, original `startLine`/`endLine`, `expandedStartLine`/`expandedEndLine`, and `provenanceStatus` (`"exact"` or `"unavailable"` when `COPY ... REPLACING` shifts prevent exact deterministic mapping).
   - **Result:** **PASS** (live Neo4j `ACCTMGR`: `0100-PROCESS-ACCOUNT` `startLine=42`, `expandedStartLine=87`, `provenanceStatus="exact"`).

2. **Whitespace Loss in Business-Rule Conditions**
   - **Files Modified:** `parser/src/main/java/com/cognivex/parser/CobolAstExporter.java`
   - **Fix:** Replaced `ctx.getText()` with ANTLR `CharStream.getText(Interval)` to retain spacing, comparison operators, and literals (`IF: ACCT-BALANCE < WS-MIN-BALANCE`, `IF: FLAG-VIP = 'Y'`).
   - **Result:** **PASS**.

3. **Dynamic `CALL` Target Misclassification & `PERFORM THRU` Span Resolution**
   - **Files Modified:** `parser/src/main/java/com/cognivex/parser/CobolAstExporter.java`, `backend/app/db/schema.py`, `backend/app/ingestion/graph_ingestor.py`, `backend/app/graph/queries.py`, `backend/app/graph/impact.py`, `frontend/src/App.tsx`, `frontend/src/components/GraphCanvas.tsx`, `frontend/src/utils/exportSvg.ts`
   - **Fix:** Distinguished `LiteralValueStmt` (`callKind="static"` -> `CALLS` to `Program`) from variable targets (`callKind="dynamic"`, `resolutionStatus="dynamic_unresolved"` -> `DynamicCallTarget` + `DYNAMIC_CALLS`). Resolved ordered `PERFORM A THRU B` execution spans across intervening paragraphs (`performKind="thru_range"`).
   - **Test Added:** `test_cobol_semantic_provenance_conditions_dynamic_call_and_perform_thru` (`backend/tests/test_day2_ingestion.py`).
   - **Result:** **PASS**.

---

## Priority 3 — SQL Schema Correctness

1. **Multi-Schema Identity, Nested Procedures & Qualified `EXEC SQL` Linking**
   - **Files Modified:** `backend/app/ingestion/sql_parser.py`, `backend/app/ingestion/sql_ingestor.py`, `backend/app/ingestion/graph_ingestor.py`
   - **Fix:** Replaced regex statement splitting with lexical SQL tokenizer (`_tokenize_sql`), nested block-depth splitter (`BEGIN ... END`, `IF ... END IF`, `CASE ... END CASE`, `$$ ... $$`), schema-qualified node IDs (`table:SCHEMA.OBJECT`), CTE exclusion (`WITH cte AS (...)`), and ambiguity-safe `EXEC SQL` linkage (`schema_qualified` vs `resolved_unique_unqualified` vs `table:AMBIGUOUS.<NAME>`).
   - **Test Added:** `test_sql_multi_schema_nested_procedure_and_qualified_exec_sql` (`backend/tests/test_stage4_5_ingestion.py`).
   - **Result:** **PASS**.

---

## Priority 4 — AI Query Routing, Citations & Provider Visibility

1. **Combined Multi-Facet Questions, `LANDSCAPE_OVERVIEW` Parameter Mismatch & Qualified Table Resolution**
   - **Files Modified:** `backend/app/ai/pipeline.py`, `frontend/src/components/RightInspector.tsx`
   - **Fix:** Replaced brittle single-intent keyword precedence with facet flags routing multi-facet queries (`"What does BATCHSET call and read?"`) to approved template `PROGRAM_CAPABILITIES_AND_DEPENDENCIES`; aligned `LANDSCAPE_OVERVIEW` keys (`programId`, `startLine`, `relSourceFile`, `relStartLine`) with `_build_citations()`; added `qualifiedName` matching to `_resolve_entities` and `DATABASE_SCHEMA_INFO`; rendered `[data-testid="ai-provider-badge"]` and explicit AI vs Deterministic heading in `RightInspector.tsx`.
   - **Test Added:** `test_priority4_combined_call_and_read_and_landscape_citations` (`backend/tests/test_day4_ai_pipeline.py`).
   - **Result:** **PASS** (6/6 pytest + live browser verification showing `Provider: ollama:qwen2.5-coder:7b`).

---

## Priority 5 & 7 — UI State Consistency, Exports & Frontend Regression Suite

1. **Inspector Synchronization, Truncation Banner, Race Safety & Compound SVG Export**
   - **Files Modified / Added:** `frontend/src/App.tsx`, `frontend/src/components/RightInspector.tsx`, `frontend/src/components/GraphCanvas.tsx`, `frontend/src/utils/exportSvg.ts`, `frontend/package.json`, `frontend/vitest.config.ts`, `frontend/src/__tests__/exportSvg.test.ts`, `frontend/src/__tests__/App.test.tsx`
   - **Fix:** Synchronized `Details` inspector when `askAI` resolves primary entity (`handleSelectNode`); added monotonic request-sequence refs preventing stale async responses from overwriting newer user selections; surfaced `[data-testid="impact-truncated-banner"]` when `impactData.truncated` is true; extracted `buildGraphSvgString` emitting compound `:parent` group rectangles in SVG export; added 8 Vitest + React Testing Library automated frontend regression tests.
   - **Results:**
     - `npm.cmd test`: **8/8 passed** (`2 passed` test files, `11.69s`).
     - `npm.cmd run build`: **Passed** (`0` TS errors, `13.65s`).
     - `python -m pytest tests -v`: **28/28 passed** (`392.35s`).
     - Scale benchmarks (501–10,000 nodes): **PASS** (10k Cold `67.6ms`, Warm `10.6ms`, clean `217`-node/`452`-edge banking baseline restored).
     - Live Browser E2E (Desktop `1440x900`, Tablet `1024x768`, Mobile `390x844`): **PASS** (`0` console/page errors, `0` horizontal overflow).

---

## Release Hardening Follow-Up (Post-`1a857a0`)

1. **Multi-Page Server-Side Compound Grouping & System Scoping**
   - **Files Modified:** `backend/app/graph/queries.py`, `backend/app/api/graph.py`, `backend/app/ingestion/graph_ingestor.py`, `backend/app/ingestion/sql_ingestor.py`, `frontend/src/types/graph.ts`, `frontend/src/api/client.ts`, `frontend/src/components/SidebarControls.tsx`, `frontend/src/components/GraphCanvas.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css`
   - **Fix:** Propagated `systemName` across `Section`, `Paragraph`, `Variable`, `BusinessRule`, `DynamicCallTarget`, `View`, and `StoredProcedure`; added `GET /api/graph/groups` (`get_group_clusters`) returning cross-page Neo4j cluster totals + aggregated inter-cluster edges (`clusterSubgraph`); added `system_id` filtering to `/api/graph/overview`, `Focus System` selector, `[data-testid="server-clusters-bar"]` with `"Cluster Map"` toggle, compound container total labels, and paginated `Expand More (+50)` (`nextOffset`).
   - **Tests Added:** `test_stage3_server_clusters_and_system_filter` (`backend/tests/test_day3_graph_api.py`), cross-page clustering & `Expand More` test (`frontend/src/__tests__/App.test.tsx`).

2. **Persistent Source Snippets for Custom Uploads, Local Copybook Priority & GitHub Config**
   - **Files Modified:** `backend/app/config.py`, `backend/app/ingestion/parser_service.py`, `backend/app/ingestion/project_ingestor.py`, `backend/app/ingestion/sql_parser.py`, `backend/app/ingestion/sql_ingestor.py`, `backend/app/ingestion/graph_ingestor.py`
   - **Fix:** Persisted bounded source excerpts on ingested `Program`, `Variable`, `BusinessRule`, `Copybook`, `Table`, `View`, and `StoredProcedure` nodes (stripped from list payloads, loaded in `get_node_details` after temp folder cleanup); prioritized `fpath.parent` before sibling copybook directories for duplicate-basename `.cpy` resolution; supported quoted `COPY` statements; added optional `GITHUB_TOKEN` env fallback in `Settings`; stripped local temp path prefix from `git clone` stderr messages.
   - **Live Verified:** Custom multi-folder ZIP (`CUSTMAIN.cbl`, `pkg_a/UTIL.cbl` + `REC.cpy`, `pkg_b/UTIL.cbl` + `REC.cpy`, `sql/ledger.sql`, `BROKEN.cbl`) + live HTTPS public GitHub clones (`https://github.com/jiuweigui/cobol`, `https://github.com/octocat/Hello-World`).

3. **AI Intent Word-Boundary Hardening & Client Timeout Alignment**
   - **Files Modified:** `backend/app/ai/pipeline.py`, `frontend/src/api/client.ts`, `backend/tests/test_day4_ai_pipeline.py`
   - **Fix:** Added `"enterprise"`/`"module"` to candidate stop-words and converted intent detection checks to word-boundary regexes so `"overview"` no longer matches SQL `"view"`; matched `include`/`includes` for copybooks and refined fallback entity routing by resolved Neo4j `nodeType`; aligned `api.askAI` client timeout (`75000ms`) cleanly above backend `ai_timeout_sec` (`45.0s`) + deterministic fallback margin.
   - **Final Suite Totals:** Backend `pytest tests -v`: **29/29 passed** (`420.21s`); Frontend `npm.cmd test`: **9/9 passed**; Frontend `npm.cmd run build`: clean; Live browser verification: **0 console errors** across Desktop & Mobile (`390x844`).
