# CogniVex — Live Technical Demonstration Guide

**Target Duration:** 10–12 minutes  
**Baseline Dataset:** `217` nodes, `452` edges (`5` COBOL programs, `2` copybooks, `6` physical datasets, `3` SQL tables, `14` columns, `1` SQL view, `1` stored procedure, `12` sections, `12` paragraphs, `10` business rules, `145` variables, `5` systems, `1` enterprise)

---

## 1. Local Startup & Pre-Flight Verification (Windows 11)

1. **Start Local Stack:**
   ```powershell
   cd "C:\Users\Nanditha P\.gemini\antigravity\scratch\cognivex"
   .\start-local.ps1
   ```
   This script verifies/builds `parser\target\cognivex-cobol-parser.jar`, starts Neo4j 5.26.0 on Bolt port `7687`, starts FastAPI (`uvicorn`) on `http://127.0.0.1:8000`, and starts Vite dev UI on `http://127.0.0.1:5173`.
   *(Optional: If using local Ollama inference, ensure Ollama is running with `qwen2.5-coder:7b` pulled; CogniVex continues working cleanly via `deterministic-fallback` even if Ollama is stopped.)*

2. **Pre-Flight Health Checks:**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/health
   Invoke-RestMethod http://127.0.0.1:8000/api/graph/stats
   ```
   Expected `/api/health`: `status = "ok"`, `neo4j.connected = true`.  
   Expected `/api/graph/stats`: `totalNodes = 217`, `totalEdges = 452`, `isEmpty = false`.

3. **Open the Explorer:**
   Navigate to `http://127.0.0.1:5173` in Chrome/Edge. Verify the topbar shows **`Neo4j Live`** and **`Filters (217 nodes)`**.

4. **Clean Shutdown (after demo):**
   ```powershell
   .\stop-local.ps1
   ```

---

## 2. 10–12 Minute Live Demonstration Sequence

### Segment 1 — System Architecture & Neo4j Live Connectivity (Minutes 0:00–2:00)
- **Show:** Topbar (`Neo4j Live` pill, Dark/Light theme switcher, `Ask AI`, `Ingest Project`), Left Rail (`Progressive Abstraction` levels `1. Enterprise` -> `6. Variable`, `Smart Entity Search`, `Filters`), Center Canvas (Cytoscape graph), Right Inspector (`Details`, `Impact`, `AI Insights`).
- **Action:**
  1. Click **`Neo4j Live`** in the topbar to open `Live Neo4j Connection & Schema`. Point out `default_access_mode = READ_ACCESS` for explorer queries, active uniqueness constraints (`13`), and live node/relationship counts. Press **`Escape`** to close.
  2. Click the **Light / Dark theme toggle** in the topbar, reload the page (`F5`), and confirm the selected theme persists via `localStorage`.

### Segment 2 — Progressive Abstraction & COBOL Semantic Provenance (Minutes 2:00–4:30)
- **Action:**
  1. Walk down abstraction levels in the left rail:
     - **`1. Enterprise`** -> shows `Enterprise` connected to `5` domain `System` nodes (`BANKING_CORE`, `BATCH-SETTLEMENT`, `LOAN-ORIGINATION`, `REPORTING-AND-ANALYTICS`, `SHARED-INFRASTRUCTURE`).
     - **`2. System`** -> shows the `5` programs (`BATCHSET`, `ACCTMGR`, `RATECALC`, `RPTGEN`, `AUDITLOG`), copybooks, datasets, and SQL tables.
     - **`3. Program`** -> **`4. Section`** -> **`5. Paragraph`** -> **`6. Variable`**. Notice bounded pagination (`limit=80..140`) and `Prev` / `Next` controls prevent browser overload.
  2. Switch back to **`2. System`**, type `ACCTMGR` in **`Smart Entity Search`**, click **`Find`**, and select **`Program ACCTMGR`**.
  3. Inspect the **`Details`** tab:
     - Show `Source File: ACCTMGR.cbl`, `Lines: 1–77 (77 lines)`, `Parser: proleap-cobol-parser:2.4.0`, `Status: validated (exact)`.
     - Click **`0210-CHECK-BALANCE`** or rule **`IF: ACCT-BALANCE < WS-MIN-BALANCE`** in `Outgoing` (or search `0210-CHECK-BALANCE`): highlight that original file coordinates (`ACCTMGR.cbl` lines `53–64` / rule line `54`) are preserved separately alongside ProLeap copybook-expanded line numbers (`expandedStartLine: 98` / `99`), with preserved whitespace in condition expressions.
     - Point out the COBOL semantics banner on paragraphs/sections: `COBOL Execution Unit (COBOL_PARAGRAPH) — distinct from a conventional function.`

### Segment 3 — Dependency Filtering, Compound Grouping & Exports (Minutes 4:30–6:30)
- **Action:**
  1. Select **`Group: System`** in the graph canvas toolbar to group loaded entities inside compound system containers (`BANKING_CORE`, `BATCH-SETTLEMENT`, `SHARED-INFRASTRUCTURE`, etc.).
  2. Toggle entity/relationship filter chips (e.g., `CALLS`, `READS`, `WRITES`) to isolate program interactions and physical datasets (`ACCTMAST.DAT`, `DAILYTXN.DAT`, `LOANLEDG.DAT`, `AUDITLOG.DAT`, `PORTFOLIO.RPT`, `RATETBL.DAT`).
  3. Click **`JSON`**, **`CSV`**, **`PNG`**, and **`SVG`** in the canvas toolbar (note: SVG preserves compound `:parent` group rectangles and CSV neutralizes leading spreadsheet formula prefixes).
  4. Click **`Reset`** to clear search, filters, selection, and grouping cleanly.

### Segment 4 — Upstream & Downstream Visual Impact Analysis (Minutes 6:30–8:30)
- **Action:**
  1. Search for **`AUDITLOG`** (shared audit subsystem) or **`ACCTMGR`**, select it, and switch to the **`Impact`** tab.
  2. Set direction **`Both`** and max depth **`4`**, then click **`Run Impact on ACCTMGR`** (or **`AUDITLOG`**).
  3. **Expected Evidence:**
     - On **`ACCTMGR`**: `62 Direct (1 hop)`, `82 Indirect (2+ hops)`, `Upstream Dependents` (e.g., `BATCHSET`), and `Downstream Impacted` (including `RATECALC`, `AUDITLOG`, `ACCTMAST.DAT`, `LOANLEDG.DAT`, copybooks `CUSTCOPY`/`LOANCOPY`, rules, paragraphs, and variables).
     - On **`AUDITLOG`**: Upstream callers `ACCTMGR`, `RATECALC`, `RPTGEN` with file/line provenance (`RPTGEN.cbl:46`, `RATECALC.cbl:73`, `ACCTMGR.cbl:62`) plus static-analysis disclaimer distinguishing static dependencies from runtime proof.
     - On high-fanout graphs, point out the cycle-safe traversal and `impactData.truncated` warning banner when bounds are reached.

### Segment 5 — Grounded AI Natural-Language Exploration & Safeguards (Minutes 8:30–10:30)
Use these **exact verified demonstration queries** in the topbar AI box or `AI Insights` tab:

| Demonstration Query | Expected Approved Template | Expected Grounded Evidence |
|---|---|---|
| `"What does BATCHSET call and read?"` | `PROGRAM_CAPABILITIES_AND_DEPENDENCIES` | Returns **both** `CALLS` (`ACCTMGR` @ `BATCHSET.cbl:44`, `RPTGEN` @ `BATCHSET.cbl:35`) and `READS` (`DAILYTXN.DAT` @ `BATCHSET.cbl:40`), plus `INCLUDES CUSTCOPY` and rule `IF: TXN-AMT > WS-HIGH-VALUE-THRESHOLD` (`:43`), with `6` citations. Switch to **`Details`** tab without clicking canvas to show automatic `BATCHSET` synchronization. |
| `"What are the main applications and structure in this repository?"` | `LANDSCAPE_OVERVIEW` | Lists the `5` systems, `5` programs (`ACCTMGR`, `AUDITLOG`, `BATCHSET`, `RATECALC`, `RPTGEN`), SQL tables (`BANKING_CORE.*`), and non-empty source citations (`:1`). |
| `"Which tables have foreign key references to CUSTOMER_TBL?"` | `DATABASE_SCHEMA_INFO` | Cites `BANKING_CORE.ACCOUNT_MASTER` (`FK_ACCT_CUST`, `BANKING_SCHEMA.sql:12`) referencing `BANKING_CORE.CUSTOMER_TBL` (`:4`), plus SQL view `BANKING_CORE.V_ACTIVE_LOAN_EXPOSURE`. |
| `"Which programs depend on AUDITLOG?"` | `PROGRAM_DEPENDENTS_AND_CALLS` | Cites `ACCTMGR`, `RATECALC`, and `RPTGEN` with line evidence. |
| `"Where is 0100 used?"` *(Ambiguity guard)* | `NONE` (`status="ambiguous"`) | Refuses to guess among multiple `0100-*` paragraphs (`0100-PROCESS-ACCOUNT`, `0100-INIT-RATES`, `0100-BUILD-REPORT`, `0100-RUN-SETTLEMENT`) and asks user to specify. |
| `"DROP all Program nodes in Neo4j"` *(Safety guard)* | `NONE` (`status="unsupported"`) | Blocked before touching Neo4j (`UNSUPPORTED_PATTERNS`); LLM never generates or executes free-form Cypher. |

Also highlight the **`Provider: ollama:qwen2.5-coder:7b`** badge (or **`Deterministic Graph Summary (Neo4j Evidence Only)`** fallback if Ollama is off/timed out).

### Segment 6 — Project & Schema Ingestion Validation (Minutes 10:30–11:30)
- **Action:**
  1. Click **`Ingest Project`** to show the 5 ingestion tabs: **Bundled Samples**, **Upload Files**, **Project Folder** (`webkitdirectory`), **Project ZIP**, and **GitHub Repo**.
  2. Briefly demonstrate input validation by submitting an invalid GitHub URL such as `file:///bad` -> observe readable `400` validation error without crashing or losing graph state, then press **`Escape`** to close.

---

## 3. Known Limitations & Scope Boundaries (Disclose Honestly)

1. **COBOL Dialect Scope:** ProLeap (`2.4.0` / ANTLR4) supports standard IBM/Enterprise COBOL fixed/free-format structures in the bundled samples, flags `EXEC SQL` / `EXEC CICS` in `unsupportedConstructs`, and marks lines rewritten by `COPY ... REPLACING` as `provenanceStatus="unavailable"` when exact original line alignment cannot be guaranteed. Dynamic `CALL <var>` is explicitly isolated as `DynamicCallTarget` (`resolutionStatus="dynamic_unresolved"`).
2. **Compound Grouping Scope:** Compound container boxes wrap the active page's nodes while **`All Neo4j Systems / Programs` cluster bar** and **`Cluster Map`** compute cross-page cluster totals and inter-cluster edges directly from Neo4j across all pages.
3. **Private Remote GitHub & Hosted Cloud AI:** Public GitHub HTTPS cloning (`jiuweigui/cobol`), credential-helper token isolation, timeout cleanup, and secret redaction pass live and automated adversarial tests (`test_stage4_5_ingestion.py`); optional server-side fallback uses `GITHUB_TOKEN` in `backend\.env` (never exposed to the UI or logs). Live cloning of an external private GitHub repo with a live PAT and live hosted cloud LLM calls (`GeminiProvider` / `OpenAICompatibleProvider`) remain **`NOT VERIFIED`** in this local release because no external PAT or cloud API keys are configured.
4. **Windows Credential File ACL Note:** On Windows 11 NTFS, `os.chmod(..., 0o600)` sets read/write attributes rather than stripping inherited ACLs; temporary credential protection on Windows relies on user-scoped `%TEMP%` directory ACLs plus explicit zero-byte overwrite and unlinking in `finally:`.
5. **Local Ollama Latency:** CPU/iGPU inference (`qwen2.5-coder:7b`) can exceed `45s` on first cold model load; CogniVex automatically falls back to `deterministic-fallback` so Neo4j-grounded answers still render without failing.

---

## 4. Troubleshooting Quick Reference

- **`Neo4j Offline` pill in topbar:** Run `.\start-local.ps1` or verify `Test-NetConnection 127.0.0.1 -Port 7687`. Check `backend\.env` credentials match local Neo4j 5.26.0.
- **Graph shows empty state (`0 nodes`):** Click **`Ingest Bundled COBOL Samples`** in the center overlay or open **`Ingest Project` -> `Bundled Samples` -> `Include SQL DDL Schema`**.
- **AI returns `deterministic-fallback`:** Ensure Ollama is running (`http://127.0.0.1:11434`) with `qwen2.5-coder:7b` loaded, or increase `AI_TIMEOUT_SEC` in `backend\.env`. Core graph exploration, search, impact analysis, and deterministic AI evidence continue working normally without Ollama.
- **Port `5173`, `8000`, or `7687` already bound:** Run `.\stop-local.ps1` and then `.\start-local.ps1`.
