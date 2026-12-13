# CogniVex — Frontend & Graph Interaction Audit

**Frontend Stack:** React `18`, TypeScript, Vite, Cytoscape.js + `cytoscape-dagre`, Light & Dark Theme Tokens (`frontend/src/index.css`)  
**Regression Verification Scope:** Code changes in `GraphCanvas.tsx`, `App.tsx`, `index.css`, and `App.test.tsx` tested via Vitest + Vite production build; post-`d7a1431` live Chromium check noted accurately below.

---

## 1. Day 5 UI & Graph Interaction Fixes Implemented

| Defect Identified in Day 1 Inspection | Root Cause | Fix Implemented | Verification Method & Result |
|---|---|---|---|
| **Restrictive zoom bounds (`15%–280%`)** | Hardcoded `minZoom: 0.15`, `maxZoom: 2.8` and matching button clamps in `GraphCanvas.tsx` | Expanded Cytoscape precision range to `minZoom: 0.02, maxZoom: 16` (`2%`–`1600%`) plus live `[data-testid="zoom-percent"]` indicator | **PASS (Vitest):** `App.test.tsx` zooms past `300%` and below `15%` |
| **Node selection wiped user zoom & pan** | `selectedId` & highlight IDs were inside the main topology/layout `useEffect` dependency array, re-running layout + `cy.fit()` on click; `ResizeObserver` also called `cy.fit()` | Decoupled topology layout from an in-place class-toggle `useEffect` for `[selectedId, upstreamIds, downstreamIds, highlightedIds]`, and removed `cy.fit()` from `ResizeObserver` | **PASS (Code/Vitest)**; **BLOCKED** in live Chromium by subagent 429 quota |
| **Wheel/trackpad zoom could scroll outer page** | Missing scroll/touch containment CSS on `.cy-container` | Added `touch-action: none; overscroll-behavior: contain;` in `frontend/src/index.css` | **PASS (CSS/Build)**; **BLOCKED** in live Chromium by subagent 429 quota |
| **No interactive edge selection / provenance bar** | Only `cy.on('tap', 'node', ...)` existed | Added `edge:selected` styling, `cy.on('tap', 'edge', ...)`, and `[data-testid="selected-edge-bar"]` displaying relationship type, source/target navigation pills, `sourceFile:startLine`, and `evidence` | **PASS (Vitest):** `App.test.tsx` taps an edge and inspects `[data-testid="selected-edge-bar"]` |
| **No reversible Collapse after expanding neighbors** | `handleExpandNode` appended nodes monotonically without undo/collapse snapshot | Added `expandedNodeIds` & `expandSnapshotsRef` snapshot stack in `App.tsx`, exposing `[data-testid="collapse-expanded-btn"]` (`handleCollapseExpanded`) | **PASS (Vitest):** `App.test.tsx` expands then collapses back cleanly |

---

## 2. Build & Regression Verification Results

- **`npm.cmd test` (`Vitest`):** **`Test Files 2 passed (2), Tests 11 passed (11)` in `3.45s`** (`src/__tests__/exportSvg.test.ts` [2 tests], `src/__tests__/App.test.tsx` [9 tests], including `collapses expanded subtree back to previous graph even after inspecting a newly expanded neighbor`).
- **`npm.cmd run build` (`tsc -b && vite build`):** Exited `0`, **`built in 6.48s`**, `0` TypeScript errors.
- **Verified Capabilities Across Automated Tests:**
  - Light/Dark theme persistence across reloads (`localStorage`).
  - Search filtering & empty `"No entities matched"` feedback.
  - `Reset` clearing search, filters, selection, and grouping consistently.
  - AI selection synchronizing `RightInspector` details (`programId` & provenance).
  - Top-level `impactData.truncated` banner visibility.
  - `SVG` export preserving `:parent` compound container groups (`exportSvg.test.ts`).
  - `JSON`, `CSV` (with formula-injection neutralization), `PNG`, `SVG` exports.

---

## 3. Live Chromium Acceptance Verification Result

- **Live Chromium Browser Suite (`inherit` model, `1440x900`, `1024x768`, `390x844`):** **PASS** across all 5 test sections (`0` console errors, `0` page errors, `0` HTTP `>= 400` responses). During initial testing, a defect was discovered where inspecting expanded neighbor `TIER-LOW` in `RightInspector` kept `Collapse` from reverting the `72`-node graph back to `23` nodes; this was fixed in `App.tsx` and `GraphCanvas.tsx`, added to `App.test.tsx`, and re-verified live across two consecutive Expand -> Collapse cycles (`72/78 -> 23/29`). See [FINAL_LIVE_BROWSER_ACCEPTANCE.md](FINAL_LIVE_BROWSER_ACCEPTANCE.md).
