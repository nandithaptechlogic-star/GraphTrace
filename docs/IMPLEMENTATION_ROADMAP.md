# CogniVex — Recommended Implementation Roadmap

Prioritized sequence to close all audited gaps without regressing existing working COBOL AST, Neo4j `READ_ACCESS`, or impact-analysis guarantees.

---

## Phase 1 — Fix Immediate Functional & UX Defects (High Impact, Low Risk)
1. **Fix Mobile Header & Search Empty States (`frontend/src/index.css`, `App.tsx`, `SidebarControls.tsx`):**
   - Wrap `.topbar` cleanly below `860px` so the NL bar and `Ingest COBOL` button never clip at `390px`.
   - Show an explicit `"No matching entities found"` state on empty search results and validate empty search submits; add `Escape`-key closing to modals; make `Reset` restore `groupMode` and clear search.
2. **Fix AI Intent Routing & Prompt Latency (`backend/app/ai/pipeline.py`):**
   - Route architecture/overview queries (`"main applications"`, `"application structure"`, `"repository"`) to `LANDSCAPE_OVERVIEW`.
   - Add a `PROGRAM_FILE_IO` approved template so `"Which files does <PROGRAM> read and write?"` queries `(p:Program)-[r:READS|WRITES]->(f)` cleanly.
   - Route `"what happens if X changes"` and `"indirectly affected"` questions to `analyze_impact()` so multi-hop indirect entities are surfaced accurately.
   - Further trim LLM evidence payload size and optionally support faster local model / hosted API so responses stay well under `15–20s`.

## Phase 2 — Dark/Light Theme System & Graph Export
3. **Dual Theme Design (`frontend/src/index.css`, `GraphCanvas.tsx`, `App.tsx`):**
   - Implement intentional Light and Dark CSS variable palettes (`[data-theme="dark"]`) persisted to `localStorage`, plus theme-reactive Cytoscape styles (high-contrast edges, label backgrounds, group containers, and selection halos in both modes).
4. **Graph & Report Export (`GraphCanvas.tsx`, `RightInspector.tsx`):**
   - Export visible Cytoscape graph as **PNG** (`cy.png()`), **SVG/JSON** subgraph, and Impact Analysis reports as **JSON / CSV**.

## Phase 3 — Large-Graph Scalability & Performance
5. **Payload Slimming & Batched Neo4j Ingestion (`queries.py`, `impact.py`, `graph_ingestor.py`):**
   - Strip multi-line `snippet` strings from list/overview/impact node serialization (load snippets strictly in `/api/graph/node/{id}`).
   - Replace sequential Cypher calls in `graph_ingestor.py` with batched `UNWIND` `MERGE` transactions.
   - Add `offset`/`limit` pagination + System-to-System aggregated edges for 1,000+ node enterprise views; fix Level-6 layout (`COSE` default + compound bounds protection); flag `_fetch_one_hop` truncation accurately.

## Phase 4 — Multi-Source Project & Schema Ingestion
6. **ZIP Upload & Local Folder Tree (`backend/app/api/ingest.py`, `IngestModal.tsx`):**
   - Safe `zipfile` extraction with ZIP-slip canonical path validation, entry count/size bomb caps, relative-path preservation, and `webkitdirectory` folder upload.
7. **GitHub Repository URL Ingestion (`backend/app/ingestion/github_ingestor.py`):**
   - Validated HTTPS clone/archive fetch (public + runtime-supplied private token), branch/commit metadata, artifact directory exclusions (`node_modules`, `.git`, `dist`, `target`), and progress reporting.
8. **Database Schema (SQL DDL) & Multi-Language AST Analyzers:**
   - SQL DDL parser (`Table`, `Column`, `PK`, `FK REFERENCES`, `StoredProcedure`) + Python/JS/TS/Java structural extractors (`Module`, `Class`, `Function`, `CALLS`, `IMPORTS`).

## Phase 5 — Public Cloud Deployment Verification
9. **Deploy to Neo4j AuraDB + Cloud Container (`infra/render.yaml`, `infra/Dockerfile`):**
   - Provision external Neo4j AuraDB + hosted AI API key + Render/Docker service and run full live smoke tests against the public URL.
