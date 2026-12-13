# CogniVex — Graph Scale & Performance Audit

## Architectural Changes (Stage 3)
1. **Batched Transactional Ingestion (`backend/app/ingestion/graph_ingestor.py`, `sql_ingestor.py`):** Replaced per-entity sequential Neo4j roundtrips with parameterized `UNWIND $rows` `MERGE` batches inside single write transactions.
2. **Slim Graph Serialization (`backend/app/graph/queries.py`):** `_serialize_node(..., include_heavy=False)` omits multi-line `snippet` payloads from `/api/graph/overview`, `/api/graph/expand`, and `/api/impact/*`, loading full source snippets on demand only in `/api/graph/node/{id}`.
3. **Server-Side Pagination & Bounding:** `/api/graph/overview` uses `SKIP $offset LIMIT ($limit + 1)` returning explicit `hasMore`, `nextOffset`, and `truncated` metadata; `/api/impact/{id}` bounds per-hop fanout (`ONE_HOP_EDGE_LIMIT = 500`) and reports `truncated = true` instead of silently dropping edges.
4. **TTL Read Cache:** 20-second in-memory cache (`_cache_get`/`_cache_set`) invalidated on every write/ingestion (`invalidate_graph_cache()`).
5. **Frontend Layout Adaptation:** `GraphCanvas.tsx` automatically chooses `concentric` layout when `nodes.length > 45` or compound grouping is active, avoiding Dagre quadratic slowdowns.

## Measured Scale Benchmarks (`task-619`)
Measured directly against live local **Neo4j 5.26.0** + **FastAPI** (`backend` process RSS recorded after each tier):

| Dataset Tier | Total Nodes in DB | Batched Ingest Time | Variable Overview (`offset=0`) | Overview Payload Size | Search Latency | Impact Analysis Latency | Backend Process RSS |
|---|---|---|---|---|---|---|---|
| **Bundled COBOL Baseline** | 195 | N/A | 37.3 ms | 61,796 B | — | 50.0 ms (`ACCTMGR`, 338,949 B) | — |
| **500-Node Tier** | 505 | 169.3 ms | 20.8 ms (`hasMore=True`) | 61,796 B | 33.2 ms | 15.1 ms | 134.2 MB |
| **1,000-Node Tier** | 1,005 | 102.6 ms | 18.2 ms (`hasMore=True`) | 61,796 B | 4.3 ms | 26.7 ms | 135.1 MB |
| **5,000-Node Tier** | 5,005 | 496.8 ms | 21.3 ms (`hasMore=True`) | 61,796 B | 8.4 ms | 30.3 ms | 137.9 MB |
| **10,000-Node Tier** | 10,005 | 584.6 ms | 23.6 ms (`hasMore=True`) | 61,796 B | 12.6 ms | 47.8 ms | 138.7 MB |

*Methodology note: Real semantically parsed COBOL files establish structural correctness (217 nodes including SQL DDL in live baseline); synthetic program/section/paragraph/variable nodes were used strictly for the 500–10,000 scale stress test above and never used to claim COBOL semantic parsing accuracy.*

## Identified Bottlenecks & Scope Limits
- At `> 1,000` edges on a single hub node, `ONE_HOP_EDGE_LIMIT = 500` caps BFS expansion per hop to protect browser/API latency while setting `truncated = true`.
- Client-side `groupMode` (`system` / `program`) groups the currently fetched paginated window rather than computing Neo4j virtual cluster aggregates across multiple pages.
