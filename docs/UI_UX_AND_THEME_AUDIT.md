# CogniVex — UI, UX & Theme Audit

**Audit Scope:** Live browser audit of `http://127.0.0.1:5173/` at `1440x900` (desktop) and `390x844` (mobile), plus full inspection of `frontend/src/App.tsx`, `frontend/src/index.css`, `frontend/src/components/GraphCanvas.tsx`, `SidebarControls.tsx`, `RightInspector.tsx`, `IngestModal.tsx`, and `Neo4jStatusModal.tsx`.

---

## 1. Theme Audit (Dark & Light Themes)

| Audit Criterion | Status | Observed Evidence |
|---|---|---|
| Light theme design | **PASS** | Warm stone background (`#f6f4ef`), crisp white panels (`#ffffff`), dark ink (`#171717`), and crimson accent (`#b91c1c`) defined in `index.css` (`:root`). |
| Dark theme design | **NOT IMPLEMENTED** | `index.css` hardcodes `color-scheme: light;` and single light CSS variables. No `[data-theme="dark"]` palette exists. |
| Theme switcher & persistence | **NOT IMPLEMENTED** | No light/dark toggle button exists in the header or settings; nothing is persisted to `localStorage`. |
| Graph canvas adaptation across themes | **NOT IMPLEMENTED** | `GraphCanvas.tsx` hardcodes light Cytoscape edge label background (`#faf9f5`), edge lines (`#a8a29e`), compound container background (`#f5f2eb`), and dark active border (`#111827`) that would lose contrast on dark backgrounds. |

---

## 2. Website Quality & Responsive Layout Audit

| Area | Status | Observed Evidence & Defects |
|---|---|---|
| Desktop layout (`1440x900`) | **PASS** | 3-column workbench (`270px` left rail, `810px` center canvas, `360px` right inspector) renders cleanly with `0` console errors. |
| Mobile layout (`390x844`) | **FAIL** | Main columns stack cleanly vertically (`y: 84..1554`), **but `.topbar` does not wrap**: NL search input collapses to `~18px` width, `Neo4j Live` wraps onto two lines, and the `Ingest COBOL` button overflows and clips off the right edge (`x: 344.6px`, right edge `469.2px` > `390px`). |
| Loading states | **PARTIAL** | Shows `"Loading knowledge graph from Neo4j..."` overlay and `"Loading entity details..."`, `"Analyzing..."`, `"Querying Graph & AI..."` button states; lacks upload progress indicator for multi-file ingestion. |
| Empty states | **PARTIAL** | Empty database overlay (`stats?.isEmpty`) works cleanly; **however, empty search results (`ZZZ_NONEXISTENT_999`) show NO feedback** — `searchResults` stays empty and gives zero "No matching entities" message. |
| Error states & Accessibility | **PARTIAL** | Backend errors render in `.error-box`; **however, pressing `Escape` does not close modals (`Neo4jStatusModal` / `IngestModal`)**, and AI markdown `**bold**` markers are stripped rather than formatted (`RightInspector.tsx:355`). |

---

## 3. Graph Node Visual Design & Interactions

| Interaction / Visual Element | Status | Observed Result |
|---|---|---|
| Node type distinction | **PASS** | 8 node types use distinct colors and Cytoscape shapes (`Enterprise` hexagon, `System` round-rect, `Program` crimson rect, `Section` blue diamond, `Paragraph` teal tag, `File` amber barrel, `BusinessRule` purple hexagon, `Variable` slate ellipse). |
| Zoom, pan, fit-to-screen | **PASS** | Toolbar Zoom In, Zoom Out, Fit Graph, and mouse wheel zoom/pan work cleanly. |
| Layout switching (`Dagre`, `COSE`, `Concentric`) | **PARTIAL** | All 3 layouts work on Levels 1–5; **on Level 6 (`Variable`, 100 nodes), Dagre renders a tall vertically clipped column with tiny unreadable labels**. |
| Visual grouping (`No Grouping`, `System`, `Program`) | **PARTIAL** | `Group by System` works cleanly on Levels 2–5; **under `6. Variable` + `Group by Program`, compound boxes compress and clip off the right edge**. |
| Lazy expansion & source navigation | **PASS** | Double-click or `Expand Selected` merges adjacent neighbors; clicking relationships in Details navigates cleanly and shows source snippets. |
| `Reset` button behavior | **PARTIAL** | Reloads current `level` + `programFilter` and clears impact/AI overlays, **but does not reset `groupMode` or clear the search box/results**. |
| Graph Export (PNG / SVG / JSON / CSV) | **NOT IMPLEMENTED** | No export button or endpoint exists anywhere in `GraphCanvas.tsx` or the backend. |
