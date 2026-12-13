# Complete Test Results — CogniVex

## 1. Backend Pytest Suite (`python -m pytest -v`)
- **Result:** **49 passed, 0 failed, 2 deprecation warnings** in `580.65s` (`0:09:40`)
- **Files Covered (11):**
  - `tests/test_day2_ingestion.py` (5 passed)
  - `tests/test_day3_graph_api.py` (3 passed)
  - `tests/test_day4_ai_pipeline.py` (7 passed)
  - `tests/test_day5_impact.py` (4 passed)
  - `tests/test_day6_security_and_integration.py` (4 passed)
  - `tests/test_multi_source_isolation.py` (3 passed)
  - `tests/test_part_c_large_graph_and_jobs.py` (2 passed)
  - `tests/test_part_d_semantic_parsers.py` (5 passed)
  - `tests/test_part_f_ai_providers.py` (2 passed)
  - `tests/test_phase1_cobol_project_isolation.py` (2 passed)
  - `tests/test_rbac_and_security.py` (5 passed)
  - `tests/test_stage4_5_ingestion.py` (7 passed)

## 2. Frontend Vitest & Production Build (`npm.cmd test && npx.cmd tsc -b && npm.cmd run build`)
- **Vitest Result:** **14 passed, 0 failed** (`src/__tests__/exportSvg.test.ts`: 2 passed; `src/__tests__/App.test.tsx`: 12 passed) in `3.09s`
- **Production Build:** `tsc -b` exit 0; `vite build` transformed `1885` modules in `5.22s` (`dist/assets/index-CSMagcTt.js` `799.49 kB` / `254.16 kB` gzip)

## 3. Live Chromium Browser Verification (`http://127.0.0.1:5173/`)
- **Desktop (`1440×900`):** **PASS** — Sign-in, RBAC (`admin`, `Admin` modal, `Neo4j Live` modal), zoom/pan/fit, search/expand/collapse, `Group by System` + `Cluster Map`, AI Insights + 7 citations, Impact tab, JSON/CSV/PNG/SVG exports, Dark/Light theme + session persistence across reload. `0` console errors, `0` failed API requests.
- **Tablet (`1024×768`):** **PASS** — All controls fit without clipping (`canvas 469×713`).
- **Mobile (`390×844`):** **PASS** (after `.topbar-actions` CSS fix) — `maxRight = 363.20px <= 390px`, `anyOverflow = false`, zero horizontal clipping.
