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

- **`npm.cmd test` (`Vitest`):** **`Test Files 2 passed (2), Tests 10 passed (10)` in `5.96s`** (`src/__tests__/exportSvg.test.ts` [2 tests], `src/__tests__/App.test.tsx` [8 tests]).
- **`npm.cmd run build` (`tsc -b && vite build`):** Exited `0`, **`built in 6.05s`**, `0` TypeScript errors.
- **Verified Capabilities Across Automated Tests:**
  - Light/Dark theme persistence across reloads (`localStorage`).
  - Search filtering & empty `"No entities matched"` feedback.
  - `Reset` clearing search, filters, selection, and grouping consistently.
  - AI selection synchronizing `RightInspector` details (`programId` & provenance).
  - Top-level `impactData.truncated` banner visibility.
  - `SVG` export preserving `:parent` compound container groups (`exportSvg.test.ts`).
  - `JSON`, `CSV` (with formula-injection neutralization), `PNG`, `SVG` exports.

---

## 3. Honest Live Browser Verification Disclosure

- Earlier pre-Day-5 browser verification runs (recorded prior to `d7a1431`) confirmed Desktop (`1440x900`), Tablet (`1024x768`), and Mobile (`390x844`) responsive layouts, zero horizontal overflow, dark/light themes, and core graph/AI flows with `0` console errors.
- **Post-`d7a1431` Day 5 Live Browser Run (`2%–1600%` zoom, wheel isolation, edge tap, collapse in Chromium):** Attempting to run the `browser` subagent (`Model: "flash"`) failed immediately with **`RESOURCE_EXHAUSTED (code 429)`** quota exhaustion. Consistent with engineering honesty rules, no substitute model was switched unprompted and live Chromium interaction with the newly added zoom/edge/collapse controls is reported honestly as **BLOCKED / NOT VERIFIED in live Chromium** (unit-tested in JSDOM `10/10` + production Vite build `0` errors).
