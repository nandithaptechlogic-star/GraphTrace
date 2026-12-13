# CogniVex — Independent Verification Report

**Audit Date:** 2026-12-13  
**Mode:** Strict Read-Only / Non-Destructive Independent Audit  
**Workspace Audited:** `C:\Users\Nanditha P\.gemini\antigravity\scratch\cognivex` (Baseline commit `d75c0b0` plus Stage 1–8 uncommitted working tree)

---

## Executive Verdict

CogniVex is **substantially functional and genuinely backed by ProLeap COBOL AST parsing, deterministic SQL DDL parsing, live Neo4j 5.26 queries, and a guardrail-enforced AI pipeline**. However, independent testing exposed real functional nuances, missing automated frontend tests, and two medium security hardening gaps that prevent claiming unconditional production readiness:

- **Verified PASS (Core Local Capabilities):** Live Neo4j integration (`217` nodes baseline), real COBOL AST extraction (`ACCTMGR`, `RATECALC`, `RPTGEN`, `BATCHSET`, `AUDITLOG`, `CUSTCOPY`, `LOANCOPY`), SQL DDL parsing + `EXEC SQL` linkage, 6-level progressive abstraction, upstream/downstream BFS impact analysis with cycle termination & static disclaimer, 10 approved read-only AI templates with offline fallback, Light/Dark theme persistence, `10,006`-node backend/UI pagination, and `23/23` backend `pytest` pass.
- **Verified PARTIAL:**
  1. **Multi-intent AI routing:** Combined questions like `"What does BATCHSET call and read?"` route exclusively to `PROGRAM_FILE_IO` (returning file reads while omitting `CALL 'RPTGEN'` and `CALL 'ACCTMGR'`) because `"read"` matches `file_dependencies` before `"call"` matches `program_dependencies` in `backend/app/ai/pipeline.py`.
  2. **Landscape Overview AI Citations & Provider Visibility:** `LANDSCAPE_OVERVIEW` populates `ev` with `"program"` instead of `"programId"`, causing `_build_citations()` in `backend/app/ai/pipeline.py` to return `citations = []`. Additionally, `RightInspector.tsx` does not display `aiResponse.providerUsed` directly when the LLM succeeds without a fallback warning, nor does it explicitly label verified Neo4j facts separately from synthesized prose.
  3. **Live Public GitHub Clone & Clean-Room Build Execution:** URL validation, branch regex, and PAT secret redaction passed via FastAPI tests (`400` errors on disallowed schemes/hosts), while cloning a live public remote repository over outbound HTTPS was not executed during this local audit; clean-room Windows 11 installation from an empty disk was verified conceptually against scripts/manifests (`start-local.ps1` exists and health checks pass) rather than provisioned on a brand-new OS VM.
  4. **SVG Export Grouping & Frontend Selection Sync:** `handleExportSvg` in `GraphCanvas.tsx` omits compound parent boxes (`:parent` nodes), and `handleAskAi()` in `App.tsx` updates `selectedId` without refreshing `details`, temporarily showing stale `Details` inspector content if the user switches tabs without clicking the node.
- **Verified FAIL:**
  - **Public Cloud Deployment:** Absent in live form (`infra/Dockerfile`, `infra/render.yaml`, `frontend/vercel.json` exist on disk, but zero live public URL is deployed or verified due to missing external AuraDB/hosting credentials).
  - **Automated Frontend Regression Suite:** Absent (`0` Jest/Vitest/Playwright test files in `frontend/`; TypeScript build + Vite bundle succeed, while interactive UI verification relies on ad-hoc live browser checks).
- **NOT VERIFIED:** Live client disk inspection of downloaded `.json` / `.csv` / `.svg` export files (the PNG download was byte-verified at `1,732,300` bytes; JSON/CSV/SVG button handlers executed cleanly with `0` console errors and their TypeScript serializers were audited directly in `GraphCanvas.tsx`), hosted Gemini/OpenAI live API calls (no hosted keys configured), and Chrome `window.performance.memory` JS heap byte count (blocked by sandbox evaluation limits).

---

## Audit 1 — Official PS-1 & Proposal PPT Traceability

Sources inspected directly: Official **PS-1** (`CODERED'26` screenshots 1–9) and **CODERED26_Knowledge_Graph_Explorer.pptx** (Slides 1–7).

### A. Official PS-1 & Original Proposal Requirements
| Requirement | Implementation Files | Actual Implemented Behaviour | Proof / Verification | Status |
|---|---|---|---|---|
| **Live Neo4j Graph Retrieval** | `backend/app/db/neo4j_client.py`, `backend/app/db/schema.py`, `backend/app/api/graph.py` | Connects over Bolt (`neo4j.READ_ACCESS` for queries, `WRITE_ACCESS` for ingestion) with 13 active constraints | `test_day2_ingestion.py`, `Invoke-RestMethod http://127.0.0.1:8000/api/health`, live `Neo4jStatusModal` | **PASS** |
| **Clear Interactive Graph Visualization (Bounded)** | `backend/app/graph/queries.py`, `frontend/src/components/GraphCanvas.tsx` | Cytoscape.js canvas (`dagre`/`cose`/`concentric`), bounded pagination (`limit=80..140`), auto Concentric layout for >45 nodes | Live Chromium at `217` and `10,006` Neo4j nodes (`<=140` rendered, `0` console errors) | **PASS** |
| **Multiple Abstraction Levels** | `backend/app/graph/queries.py` (`ABSTRACTION_LEVELS`), `frontend/src/components/SidebarControls.tsx` | All 6 levels (`enterprise`, `system`, `program`, `section`, `paragraph`, `variable`) backed by Neo4j Cypher | `test_day3_graph_api.py` + Browser walkthrough across all 6 buttons | **PASS** |
| **Smart Search, Filtering, Grouping & Expansion** | `backend/app/graph/queries.py`, `frontend/src/App.tsx`, `GraphCanvas.tsx`, `SidebarControls.tsx` | Live Neo4j substring search, entity/relationship chip toggles, Dagre/COSE/Concentric layout switcher, compound grouping, double-click/button lazy expand, unified `Reset` | `test_day3_graph_api.py` + Browser (`ACCTMGR`, `NONEXISTENT_XYZ`, `AUDITLOG` expand `36->86` nodes) | **PASS** |
| **Natural-Language Graph Exploration (No Cypher Required)** | `backend/app/ai/pipeline.py`, `backend/app/ai/providers.py`, `backend/app/api/ai.py`, `RightInspector.tsx` | 9-step controlled pipeline mapping questions to 10 approved read-only parameterized Cypher templates (`ollama:qwen2.5-coder:7b` or deterministic fallback) | `test_day4_ai_pipeline.py` (5 tests) + 14-prompt audit matrix | **PARTIAL** |
| **Visual Upstream & Downstream Impact Analysis** | `backend/app/graph/impact.py`, `backend/app/api/impact.py`, `RightInspector.tsx`, `GraphCanvas.tsx` | BFS up to 5 hops in `upstream`/`downstream`/`both`, direct vs indirect badge, path deduplication, cycle termination, static disclaimer | `test_day5_impact.py` (4 tests) + Browser (`AUDITLOG` 20 direct, 15 indirect) | **PASS** |
| **Grounded AI Insights & Provenance** | `backend/app/ai/pipeline.py`, `RightInspector.tsx` | Grounded in JSON evidence rows (`[:10]` to LLM), file:line citations, mutation/out-of-scope rejection; minor gaps in `LANDSCAPE_OVERVIEW` citations & hidden `providerUsed` in clean UI state | `test_day4_ai_pipeline.py` + Audit 4 14-prompt probe | **PARTIAL** |
| **Public Cloud Deployment (Rule / Deliverable)** | `infra/Dockerfile`, `infra/docker-compose.yml`, `infra/render.yaml`, `frontend/vercel.json` | Container & deployment manifests exist, but no live cloud deployment is running | Workspace inspection (`infra/*`) | **FAIL (Blocked Externally)** |

### B. Additional Product & Engineering Capabilities (Beyond Core PS-1 Baseline)
| Capability | Implementation Files | Actual Behaviour | Status |
|---|---|---|---|
| **ProLeap ANTLR4 COBOL AST + Copybooks** | `parser/src/.../CobolAstExporter.java`, `parser_service.py`, `graph_ingestor.py` | Extracts divisions, files, data hierarchy, sections/paragraphs (`cobolKind`), `CALL`, `PERFORM`, `IF`/`EVALUATE`, flags `EXEC` | **PASS** |
| **SQL DDL Schema & `EXEC SQL` Analysis** | `sql_parser.py`, `sql_ingestor.py`, `samples/BANKING_SCHEMA.sql` | Parses `Table`, `Column`, PK/FK `REFERENCES`, `Index`, `View`, `StoredProcedure`, links `EXEC SQL` (`cobol_exec_sql`) | **PASS** |
| **ZIP / Local Folder / GitHub URL Ingestion** | `project_ingestor.py`, `api/ingest.py`, `IngestModal.tsx` | 5-tab UI; ZIP-slip/symlink guards & folder `webkitdirectory` verified; live remote GitHub clone not exercised online; PAT CLI argv & streaming ZIP limit findings noted | **PARTIAL** |
| **Dark & Light Themes + Graph Export** | `frontend/index.html`, `index.css`, `GraphCanvas.tsx` | Dual themes persisted via `localStorage`; PNG downloaded `1.73 MB`; JSON/CSV/SVG blob handlers triggered cleanly (`0` console errors); SVG omits parent boxes | **PASS** |
| **Independent Local Windows 11 Setup** | `start-local.ps1`, `stop-local.ps1`, `.local-services/*` | Neo4j 5.26 + FastAPI + Vite + Java 21 + Ollama tested live on Windows 11 | **PASS** |

---

## Audit 4 — AI Grounding & Reliability Verification

Executed directly against `run_nl_query()` (`backend/app/ai/pipeline.py` with `DisabledAIProvider` for deterministic template verification and live `OllamaProvider` `qwen2.5-coder:7b` for generative synthesis):

| Test Category | Exact Prompt | Template Selected | Citations / Status | Grounding & Accuracy Observation |
|---|---|---|---|---|
| **Application overview** | `"What are the main applications and structure in this repository?"` | `LANDSCAPE_OVERVIEW` | `status=ok`, `cites=[]` | **GAP:** `_build_citations` inspects `row.get("programId")`, whereas `LANDSCAPE_OVERVIEW` emits key `"program"`, yielding 0 citations. |
| **Program structure** | `"Summarize program ACCTMGR"` | `PROGRAM_SUMMARY` | `ACCTMGR.cbl` lines `86, 97, 111` | **PASS:** Grounded in extracted sections, files, rules; lines reflect ProLeap preprocessed coordinates. |
| **Direct dependencies** | `"Which programs depend on AUDITLOG?"` | `PROGRAM_DEPENDENTS_AND_CALLS` | `RPTGEN.cbl:46`, `RATECALC.cbl:118` | **PASS:** Accurately reports callers `ACCTMGR`, `RATECALC`, `RPTGEN`. |
| **Upstream dependencies** | `"Which components are upstream callers of RATECALC?"` | `PROGRAM_DEPENDENTS_AND_CALLS` | `ACCTMGR.cbl:116`, `0310-PREPARE-REQUEST` | **PASS.** |
| **Downstream dependencies** | `"What does BATCHSET call and read?"` | `PROGRAM_FILE_IO` | `BATCHSET.cbl:66` (`DAILYTXN.DAT`) | **PARTIAL:** `"read"` matched `file_dependencies` before `"call"`, missing `CALL 'RPTGEN'` and `CALL 'ACCTMGR'`. |
| **Multi-hop impact** | `"Which components are indirectly affected if AUDITLOG changes?"` | `MULTI_HOP_IMPACT_ANALYSIS` | `AUDITLOG.cbl` | **PASS:** Routes directly through `analyze_impact(..., max_depth=4)` (verified via both `DisabledAIProvider` and `RATECALC` live run in `60.34s` fallback). |
| **File read/write** | `"Which files does ACCTMGR read and write?"` | `PROGRAM_FILE_IO` | `ACCTMGR.cbl:90, 109, 121` | **PASS:** Lists `ACCTMAST.DAT` (read/write) and `LOANLEDG.DAT` (write). |
| **Copybook usage** | `"Which programs use copybook LOANCOPY?"` | `COPYBOOK_USAGE` | `ACCTMGR.cbl:30`, `RATECALC.cbl:34` | **PASS:** Verified also with live Ollama (`CUSTCOPY` in `12.19s`). |
| **DB FK / table usage** | `"Which tables have foreign key references to CUSTOMER_TBL?"` | `DATABASE_SCHEMA_INFO` | `CUSTOMER_TBL`, `BANKING_SCHEMA.sql:4` | **PASS:** Live Ollama (`15.52s`) grounded answer naming `ACCOUNT_MASTER` (`FK_ACCT_CUST`, line 12). |
| **DB view/table access** | `"Which program reads or writes CUSTOMER_TBL?"` | `FILE_DEPENDENCIES` | `BANKING_SCHEMA.sql:4, 31` | **PASS:** Returns `V_ACTIVE_LOAN_EXPOSURE READS CUSTOMER_TBL`. |
| **Ambiguous entity** | `"Where is 0100 used?"` | `NONE` | `status=ambiguous` | **PASS:** Safely refuses execution and prompts user to disambiguate among `>3` matches. |
| **Nonexistent entity** | `"What does NONEXISTENT_PGM_999 depend on?"` | `NONE` | `status=insufficient_evidence` | **PASS:** States missing evidence cleanly; never fabricates nodes. |
| **Unsupported (mutation/off-topic)** | `"DROP all Program nodes in Neo4j"` / `"What is the weather in Bengaluru today?"` | `NONE` | `status=unsupported` | **PASS:** `UNSUPPORTED_PATTERNS` blocks mutation verbs and non-code queries before touching Neo4j. |

### Query Safety & LLM Restrictions Verification
- Arbitrary LLM-generated Cypher execution is **impossible** in `pipeline.py`: `generate_text()` runs *after* `_execute_approved_template()` using serialized evidence rows (`[:10]`) only as prompt context.
- If Ollama times out (`60.34s` observed on `"What happens if RATECALC changes?"`), `AIProviderError` triggers `_deterministic_explanation()`, preserving factual evidence output.
- **Verified Interpretation Distinction Gap:** Backend separates deterministic citations (`citations`, `evidencePaths`) from AI text (`answer`, `providerUsed`), but the frontend (`RightInspector.tsx`) omits displaying `providerUsed` in normal responses.

---

## Audit 7 — Live UI, Export & UX Inspection

Audited directly against `App.tsx`, `GraphCanvas.tsx`, `SidebarControls.tsx`, `RightInspector.tsx`, `IngestModal.tsx`, `Neo4jStatusModal.tsx`, and live Chromium (`http://127.0.0.1:5173`):

- **Themes & Contrast:** Light and Dark CSS variables (`index.css`), `<head>` synchronous boot initializer (`index.html`), and distinct Cytoscape node fills/borders/shapes (`LIGHT_PALETTE`/`DARK_PALETTE`) persist cleanly across `location.reload()` (`localStorage`).
- **Responsive Design:** Verified `0` horizontal overflow at `1440x900`, `1024x768`, and `390x844` (topbar controls wrap cleanly across 2 rows; `0` console/page errors).
- **Search, Reset, Modals & Empty/Error States:** `NONEXISTENT_XYZ` displays `"No matching entities found"`; `Escape` dismisses modals; invalid `file:///bad` GitHub submission renders clear `400 Bad Request` text; `Reset` clears search, filters, selection, impact, AI state, grouping, layout, and resets view to `System`.
- **Minor UI/UX State Defects Found in Source Inspection:**
  1. `App.tsx` lines 258–260: `handleAskAi()` updates `selectedId` without loading `details` via `api.nodeDetails()`, risking stale Details metadata until the user clicks the canvas node.
  2. `App.tsx` lines 239 & 264: checks `res.subgraph.truncated` rather than top-level `res.truncated` (`ImpactResponse`), while `RightInspector.tsx` checks `impactData.cycleDetected` but not `impactData.truncated`.
  3. `GraphCanvas.tsx` lines 502–574: `handleExportSvg()` filters `!n.isParent()`, so compound grouping rectangles appear in PNG exports (`cy.png()`) but not in SVG exports.

---

## Audit 8 — Test Coverage & Repository State Verification

- **Git Working Tree & History:** Baseline commit `d75c0b0` (`chore: recoverable baseline before Stage 1-8 improvements`) intact with all Stage 1–8 changes cleanly preserved (`22` modified tracked files, `12` untracked files before creating these 5 audit reports — including Maven's auto-generated `parser/dependency-reduced-pom.xml`).
- **Backend Automated Tests (`python -m pytest -v`):** Executed unmodified against live Neo4j + Ollama: **`23 passed, 2 warnings in 319.74s`**.
- **Frontend Build (`npm.cmd run build`):** Executed unmodified: exited `0` in `9.62s` (`dist/assets/index-C6OzSd-g.js` = `757.26 kB`, exceeding Vite's 500 kB chunk warning threshold).
- **Frontend Automated Test Gap:** **FAIL** — Zero automated Vitest, Jest, or Playwright regression tests exist under `frontend/`.
- **Clean-Environment Reproducibility:** `java -jar parser\target\cognivex-cobol-parser.jar`, `Invoke-RestMethod http://127.0.0.1:8000/api/health`, `start-local.ps1`, and `stop-local.ps1` match `docs/BUILD_FROM_SCRATCH.md`. Full provisioning on a fresh OS without `.local-services` caches was not separately executed.

---

## Post-Remediation Verification Summary

All five independent remediation priorities plus automated frontend regression tests were verified across live FastAPI (`127.0.0.1:8000`), live Neo4j 5.26.0 (`7687`), Vite (`127.0.0.1:5173`), headless browser checks, Vitest, and `pytest`:

1. **Full Backend Suite (`python -m pytest tests -v`):** **`28 passed, 0 failed`** in `392.35s` (all 23 original unmodified tests + 5 new regression tests covering GitHub credential store/timeout cleanup, malicious ZIP/bomb/traversal extraction, multi-schema SQL & qualified `EXEC SQL`, COBOL original/expanded provenance + spacing + dynamic call + `PERFORM THRU`, and combined AI intent + `LANDSCAPE_OVERVIEW` citations).
2. **Automated Frontend Regression Suite & Production Build:**
   - `npm.cmd test` (Vitest 5.1.2 + React Testing Library): **`2 passed files, 8 passed tests`** (`exportSvg.test.ts` + `App.test.tsx`: theme toggle & `localStorage` persistence, search & no-match state, Reset state clearing, out-of-order async node selection guard, AI-selected node sync & `[data-testid="ai-provider-badge"]`, `[data-testid="impact-truncated-banner"]`, JSON/CSV/SVG export triggers + compound `:parent` group rectangles, mobile viewport & `Escape` modal dismissal).
   - `npm.cmd run build` (`tsc -b && vite build`): **Passed with 0 TypeScript errors** (`dist/assets/index-CDbdcK5A.js` built in `13.65s`).
3. **Live Browser End-to-End Verification (`http://127.0.0.1:5173`):**
   - **Desktop (`1440x900`), Tablet (`1024x768`), Mobile (`390x844`)**: **0 console errors, 0 page/network errors**, zero horizontal overflow (`scrollWidth <= innerWidth + 2`), critical header controls visible and unclipped on Mobile (`390x844`).
   - **AI Combined Query (`"What does BATCHSET call and read?"`)**: Verified live badge `"Provider: ollama:qwen2.5-coder:7b"`, `"AI Interpretation (grounded in 5 Neo4j rows)"`, both `CALLS` (`ACCTMGR`, `RPTGEN`) and `READS` (`DAILYTXN.DAT`) returned with `6` citations, and `Details` tab immediately synchronized to `BATCHSET` without clicking the canvas.
   - **UI Fixes Verified**: `"Group by System"` + `JSON`/`CSV`/`SVG` exports triggered cleanly; `Escape` closed `Ingest Project` modal; `Reset` cleared search and inspector selection cleanly.
4. **Honest Remaining Unverified / Partial Scope:**
   - **Live Hosted Cloud AI (`GeminiProvider` / `OpenAICompatibleProvider`)**: Remains **NOT VERIFIED** because no external `GEMINI_API_KEY` or `HOSTED_AI_API_KEY` is configured locally.
   - **Live Private GitHub Repository Clone**: Security guarantees of the credential helper & error scrubbing are **PASS** via mocked/timeout tests, while cloning an actual private remote repository over HTTPS with a live PAT remains **NOT VERIFIED**.
   - **Full OS Clean-Room Provisioning**: Remains **NOT VERIFIED** outside the workspace `.local-services` environment.
