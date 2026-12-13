# CogniVex — Live Technical Demonstration Guide

**Target Duration:** 10–12 minutes  
**Baseline Dataset:** `217` nodes, `452` edges (`5` COBOL programs, `2` copybooks, `6` physical datasets, `3` SQL tables, `14` columns, `1` SQL view, `1` stored procedure, `12` sections, `12` paragraphs, `10` business rules, `145` variables, `5` systems, `1` enterprise)

---

## 1. Local Startup & Pre-Flight Verification (Windows 11)

1. **Start Local Stack:**
   *(If Windows PowerShell defaults to `Restricted` execution policy, invoke via `-ExecutionPolicy Bypass`:)*
   ```powershell
   cd "C:\Users\Nanditha P\.gemini\antigravity\scratch\cognivex"
   powershell -ExecutionPolicy Bypass -File .\start-local.ps1
   ```
   This builds/verifies `parser\target\cognivex-cobol-parser.jar`, starts Neo4j `5.26.0` on Bolt port `7687`, starts FastAPI (`uvicorn`) on `http://127.0.0.1:8000`, and starts Vite dev UI on `http://127.0.0.1:5173`.
   *(Optional: If using local Ollama inference, ensure Ollama is running with `qwen2.5-coder:7b`; CogniVex operates reliably via `deterministic-fallback` even when Ollama is stopped.)*

2. **Pre-Flight Health Checks:**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/health
   Invoke-RestMethod http://127.0.0.1:8000/api/graph/stats
   ```
   Expected `/api/health`: `status = "ok"`, `neo4j.connected = true`.  
   Expected `/api/graph/stats`: `totalNodes = 217`, `totalEdges = 452`, `isEmpty = false`.

3. **Open the Explorer:**
   Navigate to `http://127.0.0.1:5173`. Verify the topbar shows **`Neo4j Live`** and **`Filters (217 nodes)`**.

4. **Clean Shutdown (after demo):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\stop-local.ps1
   ```

---

## 2. 10–12 Minute Live Demonstration Sequence

### Segment 1 — System Architecture & Neo4j Live Connectivity (Minutes 0:00–2:00)
- **Show:** Topbar (`Neo4j Live` pill, Dark/Light theme switcher, `Ask AI`, `Ingest Project`), Left Rail (`Progressive Abstraction` levels `1. Enterprise` -> `6. Variable`, `Smart Entity Search`, `Filters`), Center Canvas (Cytoscape graph), Right Inspector (`Details`, `Impact`, `AI Insights`).
- **Action:**
  1. Click **`Neo4j Live`** in the topbar to open `Live Neo4j Connection & Schema`. Point out `READ_ACCESS` mode for explorer queries, `14` constraints / `24` indexes in Neo4j `5.26.0`, and live counts. Press **`Escape`** to close.
  2. Toggle **Light / Dark** theme, reload the page (`F5`), and confirm theme preference persists via `localStorage`.

### Segment 2 — Progressive Abstraction, Continuous Zoom & COBOL Semantics (Minutes 2:00–4:30)
- **Action:**
  1. Walk down abstraction levels in the left rail:
     - **`1. Enterprise`** -> shows `Enterprise` connected to `5` domain `System` nodes (`BANKING_CORE`, `BATCH-SETTLEMENT`, `LOAN-ORIGINATION`, `REPORTING-AND-ANALYTICS`, `SHARED-INFRASTRUCTURE`).
     - **`2. System`** -> **`3. Program`** -> **`4. Section`** -> **`5. Paragraph`** -> **`6. Variable`** (bounded pagination `offset`/`limit`/`hasMore`).
  2. On **`3. Program`**, demonstrate **continuous zoom (`2%–1600%`)** via the zoom indicator (`zoom-percent`) or mouse wheel / trackpad inside the canvas (page vertical scroll stays locked). Click **`ACCTMGR`** in canvas or search -> point out zoom remains preserved where you placed it instead of snapping back.
  3. Inspect the **`Details`** tab for **`ACCTMGR`**, and tap a visible graph **edge** to highlight the **Selected Edge Provenance Bar** (relationship type, source -> target quick-jump buttons, `sourceFile:line`, and evidence).
  4. Click **`Expand Selected`**, then click **`Collapse`** in the canvas toolbar to revert expanded neighbor additions cleanly.

### Segment 3 — Dependency Filtering, Compound Grouping & Exports (Minutes 4:30–6:30)
- **Action:**
  1. Select **`Group: System`** to organize visible entities into domain containers, or view the **All Neo4j Clusters** bar / `Cluster Map` across paginated data.
  2. Toggle relationship chips (`CALLS`, `READS`, `WRITES`) to isolate dependencies on datasets (`ACCTMAST.DAT`, `DAILYTXN.DAT`, `LOANLEDG.DAT`, `AUDITLOG.DAT`, `PORTFOLIO.RPT`, `RATETBL.DAT`).
  3. Export via **`JSON`**, **`CSV`** (spreadsheet-safe formula escaping), **`PNG`**, and **`SVG`** (preserves `:parent` compound boxes).
  4. Click **`Reset`** to clear search, filters, selection, and grouping.

### Segment 4 — Upstream & Downstream Visual Impact Analysis (Minutes 6:30–8:30)
- **Action:**
  1. Select **`RATECALC`** or **`ACCTMGR`**, open **`Impact`**, set direction **`Both`** and max depth **`4`**, and click **`Run Impact`**.
  2. **Expected Evidence:**
     - **`RATECALC`:** `9` upstream callers/ancestors and `79` downstream dependents/items across bounded hops (`ONE_HOP_EDGE_LIMIT = 500`), cycle-safe traversal, and explicit static-dependency disclaimer (`impactData.truncated` banner shown whenever bounds are hit).
     - **`AUDITLOG`:** Upstream callers `ACCTMGR` (`:62`), `RATECALC` (`:73`), `RPTGEN` (`:46`) with source lines.

### Segment 5 — Grounded AI Natural-Language Exploration & Safeguards (Minutes 8:30–10:30)
- **Recommended Verified Queries:**
  - `"What does BATCHSET call and read?"` -> `PROGRAM_CAPABILITIES_AND_DEPENDENCIES` (`ACCTMGR` `:44`, `RPTGEN` `:35`, `DAILYTXN.DAT` `:40`, `CUSTCOPY`, rule `:43`, `6` citations).
  - `"What systems and applications exist in this repository?"` -> `LANDSCAPE_OVERVIEW` (`8` citations across systems/programs/tables).
  - `"Which tables have foreign key references to CUSTOMER_TBL?"` -> `DATABASE_SCHEMA_INFO` (`BANKING_CORE.ACCOUNT_MASTER` -> `CUSTOMER_TBL`, `BANKING_SCHEMA.sql`).
  - `"Which programs depend on AUDITLOG?"` -> `PROGRAM_DEPENDENTS_AND_CALLS` (`ACCTMGR`, `RATECALC`, `RPTGEN`).
  - `"Where is 0100 used?"` -> `status="ambiguous"` guardrail (`>=4` matching `0100-*` paragraphs).
  - `"DROP all Program nodes in Neo4j"` -> `status="unsupported"` guardrail (blocked prior to Neo4j).

### Segment 6 — Multi-Source Project Ingestion Validation (Minutes 10:30–11:30)
- Click **`Ingest Project`** -> show **Bundled Samples**, **Upload Files**, **Project Folder**, **Project ZIP**, and **GitHub Repo**.
- Optionally enter an invalid URL (`file:///bad`) -> verify immediate `400` validation error without losing canvas state, then close with **`Escape`**.

---

## 3. Known Limitations & Scope Boundaries (Disclose Honestly)

1. **COBOL Dialect Scope:** ProLeap (`2.4.0` / ANTLR4 COBOL-85) supports standard structured COBOL-85 samples; `EXEC SQLIMS` / `EXEC CICS` blocks are flagged in `unsupportedConstructs` without generating fake schema edges; rewritten `COPY ... REPLACING` lines mark ambiguous line offsets as `provenanceStatus="unavailable"`; dynamic `CALL <var>` creates explicit `DynamicCallTarget` (`resolutionStatus="dynamic_unresolved"`).
2. **Private Remote GitHub & Hosted Cloud AI:** GitHub token auth uses in-memory `GIT_CONFIG_COUNT` (`http.https://github.com/.extraheader`) without writing PAT files to Windows NTFS (`test_stage4_5_ingestion.py`), and `GITHUB_TOKEN`/`GEMINI_API_KEY`/`HOSTED_AI_API_KEY` remain unconfigured locally—live private repo cloning and hosted cloud LLM inference are **`BLOCKED / NOT VERIFIED`** without user credentials.
3. **Local Ollama Latency:** Local `qwen2.5-coder:7b` can exceed `60s` on heavy dense prompts; CogniVex cleanly falls back to `deterministic-fallback` with Neo4j citations intact.
4. **Live Browser Re-Verification Note:** The Vitest suite (`10/10`) and production Vite build (`0` TS errors) verified the Day 5 zoom (`2%–1600%`), edge tap, and collapse controls; a live Chromium re-run of those post-`d7a1431` controls was **`BLOCKED`** when the browser subagent hit `flash` 429 quota exhaustion.

---

## 4. Troubleshooting Quick Reference

- **PowerShell blocks `.ps1` script execution:** Run `powershell -ExecutionPolicy Bypass -File .\start-local.ps1` (or `stop-local.ps1`).
- **`Neo4j Offline` pill:** Run `Test-NetConnection 127.0.0.1 -Port 7687` and check `backend\.env`.
- **Empty graph (`0` nodes):** Click **`Ingest Bundled COBOL Samples`** in the empty canvas prompt.
- **Ports already bound (`5173`/`8000`/`7687`):** Run `powershell -ExecutionPolicy Bypass -File .\stop-local.ps1`, then relaunch.
