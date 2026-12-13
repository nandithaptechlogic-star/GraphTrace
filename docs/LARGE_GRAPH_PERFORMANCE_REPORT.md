# Large Graph Performance Report — CogniVex

## 1. Live Neo4j Baseline Measurements (`Neo4j 5.26.0 Community`, `cognivex_reader`)
- **Active Dataset:** `217` nodes, `452` edges (`Variable: 145, Column: 14, Section: 12, Paragraph: 12, BusinessRule: 10, File: 6, System: 5, Program: 5, Table: 3, Copybook: 2, Enterprise: 1, View: 1, StoredProcedure: 1`)
- **Measured Uncached Latencies:**
  - `get_overview_subgraph(level='system', limit=120)`: **`13.0 ms`**
  - `search_entities(query='RATECALC', limit=30)` (using `cognivex_entity_ft` full-text index): **`10.6 ms`**
  - `analyze_impact('prog:DEFAULT:RATECALC', direction='both', max_depth=4)`: **`37.1 ms`** (`62` direct, `26` indirect)

## 2. Scalability Architecture Implemented (Part C)
- **Server-Side Filtering Before Pagination:** `node_types` and `rel_types` filters execute inside Neo4j Cypher on `/api/graph/overview`, `/api/graph/expand/{id}`, and `/api/graph/groups` prior to `LIMIT` (`test_part_c_large_graph_and_jobs.py`).
- **Keyset Cursor Pagination & Full-Text Index:** Base64url `(sortKey, anchorId)` keyset `cursor` pagination alongside `cognivex_entity_ft` Neo4j full-text index (`schema.py`, `queries.py`).
- **Whole-Project Grouping:** `get_group_clusters` aggregates across all Neo4j pages (with `System` / `Program` chips and `Cluster Map`), independent of loaded page size.
- **Cytoscape Stability:** Theme toggles update node palette & stylesheet via `cy.batch(...)` without clearing elements or re-running layout; Dagre auto-switches to Concentric for `>45` nodes or compound grouping with explicit UI banner disclosure.
- **Bounded Async Ingestion Jobs:** `IngestJobManager` (`ThreadPoolExecutor(max_workers=2)`) supports up to `5,000` files under `50 MB` streamed ZIP bomb / `5 MB` per-file limits, verified on a `1,050`-file ZIP (`test_async_zip_ingestion_job_handles_over_1000_files_and_prevents_duplicates`).
