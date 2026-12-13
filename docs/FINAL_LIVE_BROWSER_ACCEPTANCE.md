# CogniVex — Final Live Browser Acceptance Report

**Target Application:** `http://127.0.0.1:5173/` (live Vite UI + live FastAPI backend on `http://127.0.0.1:8000` + Neo4j `5.26.0` Bolt `127.0.0.1:7687`, `217` nodes / `452` edges baseline)  
**Browser Runtime:** Chromium Webview (`inherit` model verification session `13acaa6e-179a-4099-a69c-33199423b50b`, host-verified origin `http://127.0.0.1:5173`, `blocked_origins: none`)  
**Viewports Tested:** Desktop (`1440x900`), Tablet (`1024x768`), Mobile (`390x844`)  
**Console Errors:** `0` | **Page Errors:** `0` | **HTTP >= 400 Responses:** `0`

---

## 1. Workflow Acceptance Matrix

| Section | Tested Workflow | Actual Observed Result | Status |
|---|---|---|---|
| **1. Graph Navigation (`1440x900`)** | Continuous zoom in (`ZoomIn` button), upper bound, high-zoom pan, canvas node tap at `370%`, continuous zoom out, `Fit`, wheel/pinch zoom isolation | At `3. Program` (`23 nodes • 29 edges`), Zoom In progressed cleanly past `300%` (`349% -> 1331%`) to upper bound `1600%`. Mouse drag pan at `1600%` kept zoom at `1600%`. Tapping canvas node `ACCTMGR` at `370%` opened `RightInspector` Details while preserving `370%` zoom. Zoom Out reached lower bound `2%`; `Fit graph` restored `24%`. Over `.cy-container`, wheel/pinch deltas (`-120`, `+120`, `-35` `ctrlKey`) adjusted zoom (`5% -> 10% -> 4% -> 5%`) with `window.scrollY = 0` throughout. *(Note: picking `ACCTMGR` from Search results replaces/expands neighborhood to `72` nodes `Auto Concentric` and resets zoom to `5%` for the expanded view; tapping an already-rendered canvas node preserves zoom.)* | **PASS** |
| **2. Relationship Interaction** | Canvas edge tap (`selected-edge-bar`), type/endpoints/provenance verification, Source & Target navigation pills, Clear, subsequent node selection | At `3. Program`, clicking visible edge at `(477.5, 377.3)` displayed `[data-testid="selected-edge-bar"]`: `APPLIES`, `BATCHSET -> IF: TXN-AMT > WS-HIGH-VALUE-THRESHOLD`, `(BATCHSET.cbl:43)`. Clicking `Source` selected `BATCHSET`; re-selecting edge and clicking `Target` selected `IF: TXN-AMT > WS-HIGH-VALUE-THRESHOLD`. Clicking `Clear` dismissed the bar cleanly and canvas node click (`ACCTMGR`) worked normally. | **PASS** |
| **3. Expansion & Collapse** | Expand `ACCTMGR`, inspect expanded neighbor (`TIER-LOW`), collapse back to previous graph, repeat Expand -> Collapse twice | Initial test caught a real defect: inspecting `TIER-LOW` in `RightInspector` triggered a redundant zero-delta expand snapshot and `Collapse` was hidden/unresponsive when selection changed away from `ACCTMGR`. **Fixed & Re-Verified (`Steps 79–98`):** Expanding `ACCTMGR` (`23 nodes • 29 edges -> 72 nodes • 78 edges`) showed `Collapse`; clicking neighbor `TIER-LOW` updated `RightInspector` to `TIER-LOW` while keeping `Collapse` visible (`true`); clicking `Collapse` restored `Showing 23 nodes • 29 edges`, hid `Collapse`, and re-selected surviving `ACCTMGR` automatically. Second Expand -> Collapse cycle replicated exact restoration (`72/78 -> 23/29`). | **PASS (Fixed & Re-Verified)** |
| **4. Visual & Responsive UI** | Dark/Light theme switching + reload persistence; Desktop (`1440x900`), Tablet (`1024x768`), Mobile (`390x844`) | `data-theme="dark"` toggled cleanly to `"light"`, persisted across `page.reload()` as `"light"`. Zero horizontal overflow across Desktop (`1219.2px <= 1440px`), Tablet (`240+469+315 = 1024px`), and Mobile (`375.2px <= 390px`); header, search, AI bar, canvas toolbar, and inspector tabs remained accessible without overlap/clipping. | **PASS** |
| **5. End-to-End Regressions** | Search (`RATECALC` & no-match), Filters & Reset, 6 Abstraction Levels, AI Q&A, Impact Analysis, Source Inspector, Exports, Modals | `"RATECALC"` matched; `"NONEXISTENT_XYZ"` showed `"No matching entities found for “NONEXISTENT_XYZ”."`; `Group by System` + `CALLS`/`Program` filters updated graph and `Reset` cleared cleanly to `21 nodes • 31 edges`. All 6 abstraction levels (`Enterprise` `6/5`, `System` `21/31`, `Program` `23/29`, `Section` `29/24`, `Paragraph` `39/31`, `Variable` `80/96`) rendered bounded subgraphs. AI query `"What does BATCHSET call and read?"` returned `PROGRAM_CAPABILITIES_AND_DEPENDENCIES` (`ollama:qwen2.5-coder:7b`), `6` citations, synced graph (`6/5`). Impact on `RATECALC` showed `Direct: 62`, `Indirect: 26`, `Upstream (9)`, `Downstream (79)`, static disclaimer, and red visual highlight (`89/184`). Inspector displayed `RATECALC.cbl` lines `1–94` + COBOL source. `JSON`, `CSV`, `PNG` downloads succeeded and `SVG` triggered `cognivex-system.svg` cleanly (host-browser SVG download sandbox note below). `Ingest Project` (5 tabs) & `Neo4j Live` (`14` constraints, `13` labels, `14` edge types) opened and closed via `Escape`. | **PASS** |

---

## 2. Defect Discovered & Fix Verified

- **Defect:** Expanding `ACCTMGR` (`23 -> 72` nodes) and then clicking an expanded neighbor (`TIER-LOW`) in `RightInspector -> Outgoing` called `handleExpandNode` again (pushing a redundant zero-delta snapshot) and/or changed `selectedId` away from `expandedNodeIds`, causing `Collapse` to disappear or leave `72` nodes uncollapsed.
- **Files Fixed:**
  - `frontend/src/App.tsx`: Replaced snapshot map with an ordered snapshot stack (`expandSnapshotsRef`), recorded snapshots only when `expand` adds elements or `sub.hasMore` is true, routed `RightInspector` `onNavigateNode` directly to `handleSelectNode(id)` when `id` is already in `rawNodes`, and restored selection to `entry.nodeId` if collapse removes the inspected neighbor (`TIER-LOW`).
  - `frontend/src/components/GraphCanvas.tsx`: Kept `[data-testid="collapse-expanded-btn"]` visible whenever `canCollapseSelected` (`expandedNodeIds.size > 0`) is true.
  - `frontend/src/__tests__/App.test.tsx`: Added Vitest regression `collapses expanded subtree back to previous graph even after inspecting a newly expanded neighbor`.
- **Re-Verification Result:** Vitest **`Test Files 2 passed (2), Tests 11 passed (11)`** (`3.45s`), Vite build **`6.48s` (`0` TS errors)**, and live Chromium Section 3 re-verification (`Steps 79–98`) **PASS** across 2 Expand -> Collapse cycles with `0` console/page/HTTP errors.

---

## 3. Host-Verified Evidence & Remaining Limitations

- **Host-Verified Artifacts:**
  - Initial 5-section acceptance end frame: `C:/Users/Nanditha P/.gemini/antigravity/brain/b920f391-2c3d-4638-9d1e-83e2eaa7f4f9/browser_evidence/13acaa6e-179a-4099-a69c-33199423b50b/final_step_73.png`
  - Post-fix Section 3 verification end frame: `C:/Users/Nanditha P/.gemini/antigravity/brain/b920f391-2c3d-4638-9d1e-83e2eaa7f4f9/browser_evidence/13acaa6e-179a-4099-a69c-33199423b50b/final_step_98.png`
- **Remaining Limitations:**
  - In the automated browser sandbox, `SVG` file saving was blocked by the browser tool's `.svg` download security policy even though the app dispatched the `image/svg+xml` export (`cognivex-system.svg`) cleanly without errors (`exportSvg.test.ts` [2 tests] and `App.test.tsx` verify SVG blob generation directly).
  - As in prior audits, external private GitHub PAT cloning, hosted cloud LLM keys, and remote public cloud deployment remain unverified without external credentials.
