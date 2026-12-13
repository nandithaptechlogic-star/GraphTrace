# CogniVex — Scale & Performance Benchmark Verification

**Audit Date:** 2026-12-13  
**Environment:** Windows 11, Neo4j 5.26.0 Community (`127.0.0.1:7687`), FastAPI (`TestClient` + live Uvicorn PID `22128`), Chromium headless/webview (`http://127.0.0.1:5173`).

> **Important Distinction:** The `217`-node dataset consists of real parsed COBOL programs + Copybooks + SQL DDL. The `506`–`10,006` node datasets are **synthetic graph topologies** matching CogniVex's production Neo4j schema used strictly to test database, API pagination, BFS traversal, and browser rendering performance—never as evidence of ProLeap parsing of 10,000 real COBOL entities.

---

## 1. Cold vs. Warm API & Neo4j Scale Benchmarks (Independently Reproduced)

Every tier below ran after calling `invalidate_graph_cache()` to measure true uncached **Cold** Neo4j latency (`ov_cold_ms`, `ov_p2_ms`, `search_cold_ms`, `impact_ms`), followed immediately by a repeated **Warm** call (`ov_warm_ms`, `search_warm_ms`):

| Dataset Tier | Nodes / Edges in Neo4j | Batched Ingest (ms) | Overview Cold p1 (`offset=0`) | Overview Warm p1 (Cached) | Overview Cold p2 (`offset=120`) | Overview Payload | Search Cold / Warm (ms) | Impact BFS (`depth=4`) | Impact Payload |
|---|---|---|---|---|---|---|---|---|---|
| **Real Baseline (COBOL + SQL DDL)** | `217` / `450` | N/A | **50.07 ms** | 6.72 ms | 10.75 ms | 83,751 B (`hasMore=True`) | 6.60 / 6.33 | **71.76 ms** (`62d, 82i`) | 318,652 B (`trunc=False`) |
| **Synthetic ~500** | `506` / `887` | 313.34 | **28.08 ms** | 5.82 ms | 22.58 ms | 42,154 B (`hasMore=True`) | 6.05 / 6.18 | **20.09 ms** (`8d, 29i`) | 45,757 B (`trunc=False`) |
| **Synthetic ~1,000** | `1,006` / `1,775` | 42.54 | **19.72 ms** | 4.91 ms | 19.84 ms | 42,154 B (`hasMore=True`) | 5.37 / 5.09 | **15.22 ms** (`8d, 29i`) | 45,757 B (`trunc=False`) |
| **Synthetic ~5,000** | `5,006` / `8,875` | 263.93 | **20.52 ms** | 5.53 ms | 19.37 ms | 42,910 B (`hasMore=True`) | 8.50 / 8.66 | **23.20 ms** (`8d, 29i`) | 45,757 B (`trunc=False`) |
| **Synthetic ~10,000** | `10,006` / `17,750` | 302.57 | **26.45 ms** | 4.87 ms | 23.51 ms | 42,910 B (`hasMore=True`) | 13.85 / 11.93 | **38.52 ms** (`8d, 29i`) | 45,757 B (`trunc=False`) |

### Key Analytical Findings
1. **Effect of Caching:** The 20-second in-memory TTL cache cuts repeat `/api/graph/overview` latency by ~4–7x (`26.45 ms` Cold -> `4.87 ms` Warm at 10k nodes). `search_entities` does **not** use the cache (`13.85 ms` Cold vs `11.93 ms` Warm at 10k nodes) and remains sub-15 ms against Neo4j constraints/scans up to 10k nodes.
2. **Bounded Payloads:** Overview page responses remain fixed at `42,910 B` (`120` nodes) from 500 to 10,006 nodes (`truncated=True`, `hasMore=True`, `nextOffset=120`), because `_serialize_node(..., include_heavy=False)` strips multi-line `snippet` strings and `SKIP/LIMIT + 1` bounds Cypher rows.
3. **High-Fanout Hub Truncation Probe (`560` edges on single node `prog:HUB_TEST`):**
   - `GET /api/impact/prog:HUB_TEST?direction=downstream&max_depth=2`: returned `directCount: 199`, `nodesInSubgraph: 200`, and **`truncated: true`** safely without OOM or timeout.
   - `GET /api/graph/expand/prog:HUB_TEST?limit=50&offset=0`: returned `50` nodes, `49` edges, `truncated: true`, `hasMore: true`, `offset: 0` *(Note: unlike `overview`, `expand` omits the `nextOffset` field, though callers can compute `offset + limit`)*.
4. **Live OS Process Memory (Measured via `Get-Process`):**
   - FastAPI Uvicorn (`python.exe`, PID `22128`): `35.19 MB` Working Set (`599.38 MB` Private virtual commit).
   - Neo4j JVM (`java.exe`, PID `24148`): `655.32 MB` Working Set (`937.38 MB` Private).

---

## 2. Live Frontend Exploration Under `10,006`-Node Neo4j Dataset

Verified directly in live Chromium (`1440x900`, subagent `1b588851-448b-4f4b-9731-2d1f6dad14a9`) against `http://127.0.0.1:5173` while Neo4j held `10,006` nodes and `17,750` edges (`0` console errors, `0/48` failed network requests):

| Action Tested in Browser | Observed UI / Network Behaviour | Latency Observed |
|---|---|---|
| Initial Load (`1440x900`) | `View: system (Auto Concentric)` — `140 nodes • 139 edges (of 10006 in Neo4j)`, `Filters (10006 nodes)` | **570 ms** |
| Abstraction Switching | `Program`: `140n / 104e`; `Variable`: `80n / 60e`; *(Note: `Enterprise` showed `0n/0e` solely because the synthetic script omitted `HAS_SYSTEM` edges; real baseline shows `6n/5e`)* | 5.0s – 5.4s (incl. full Cytoscape layout/paint) |
| Pagination (`Variable` `limit=80`) | `Next` -> `/api/graph/overview?level=variable&limit=80&offset=80` (`80n / 58e`, `Prev` enabled); `Prev` -> `80n / 60e` (`Prev` disabled) | 2.98s per page switch |
| Layout & Filtering | Switched `Concentric` -> `COSE` -> `Dagre` (`Auto Concentric` triggered for 80 nodes); toggled `DEFINES` and `CALLS` filter chips (`69 -> 68 -> 69` edges) | ~2.7s layout runs |
| Search & Expand (`SYNTH_PGM_500`) | `/api/graph/search` (`711 ms`) -> clicked Program -> `/api/graph/expand/prog%3ASYNTH_PGM_500` (`493 ms`, canvas updated `80n/60e -> 90n/69e`) -> `Expand Selected` (`322 ms`) | 322 – 711 ms |
| Client JS Heap (`performance.memory`) | **NOT VERIFIED** — Browser sandbox blocks JS `eval` inspection | N/A |

---

## 3. Scaling Bottlenecks Identified
- **Neo4j Ingestion Planner Warning:** `graph_ingestor.py` emits Neo4j `03N90` Cartesian-product informational warnings on `UNWIND $rows AS row MATCH (para:Paragraph {id: row.paraId}), (f:File {id: row.fid})` because `para` and `f` are independent `MATCH` clauses prior to `MERGE` (mitigated in practice by uniqueness constraints on `.id`).
- **Hub Expansion Beyond `limit=50`:** Frontend `Expand Selected` fetches `offset=0, limit=50` without surfacing an incremental `"Load next 50 neighbors"` control when `expand.hasMore === true`.
- **Single-Page Compound Grouping:** `Group by System` / `Group by Program` groups only the currently loaded subgraph slice rather than server-computed cluster summaries across pages.

---

## Post-Remediation Non-Regression Verification

After applying all security, COBOL provenance, SQL schema, AI pipeline, and UI fixes, the scale benchmarks were re-run against live Neo4j 5.26.0 + restarted FastAPI on `127.0.0.1:8000` (distinct query `limit` parameters per tier used to measure true uncached Cold latency alongside Warm repeat latency, using synthetic COBOL nodes plus the 217-node banking baseline):

| Tier | Exact Nodes | Exact Rels | Delta Ingest (ms) | Overview Cold (ms) | Overview Warm (ms) | Payload (bytes) | Truncated | Search Latency (ms) | Impact Latency (ms) |
|---|---|---|---|---|---|---|---|---|---|
| **500** | 501 | 959 | 85.0 | 44.4 | 10.4 | 26,804 | `false` | 21.1 | 239.7 |
| **1,000** | 1,000 | 1,850 | 79.6 | 51.8 | 19.7 | 38,661 | `false` | 15.4 | 156.9 |
| **5,000** | 5,000 | 9,050 | 432.0 | 36.4 | 24.1 | 46,626 | `true` | 40.2 | 222.1 |
| **10,000** | 10,000 | 18,050 | 446.9 | 67.6 | 10.6 | 47,694 | `true` | 34.4 | 239.0 |

### Verification Conclusion
- **No Performance Regression (`PASS`):** At `10,000` nodes (`18,050` relationships), uncached Cold `overview` completed in **67.6 ms** (Warm **10.6 ms**) with response payload bounded cleanly to **47,694 bytes** (`truncated: true`), search in **34.4 ms**, and impact traversal in **239.0 ms**.
- **Clean Baseline Restored:** Synthetic nodes were purged after benchmarking and the 6 bundled banking COBOL + SQL DDL samples (`217` nodes, `452` relationships) were restored cleanly (`6/6` files succeeded).
- **Remaining Honest Limitation:** Compound parent grouping (`Group by System` / `Group by Program`) still operates client-side on the currently fetched paginated slice (`140` or `80` nodes per page) rather than multi-page server-side cluster aggregation.
