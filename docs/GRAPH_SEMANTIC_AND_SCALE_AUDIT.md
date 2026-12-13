# CogniVex — Knowledge Graph Semantic Correctness & Scale Audit

**Neo4j Runtime:** Neo4j Community Edition `5.26.0` (Bolt `127.0.0.1:7687`)  
**Clean Semantic Baseline (`samples/` + `BANKING_SCHEMA.sql`):** **`217` nodes, `452` edges**

---

## 1. Neo4j Schema Integrity (Live Verified)

Queried directly from Neo4j (`verify_day2_3_4_6.py`):
- **`SHOW CONSTRAINTS`:** **`14` active constraints** (node `id` uniqueness across `Enterprise`, `System`, `Program`, `Section`, `Paragraph`, `Variable`, `Copybook`, `File`, `Table`, `Column`, `View`, `StoredProcedure`, `BusinessRule`, `DynamicCallTarget`).
- **`SHOW INDEXES`:** **`24` active indexes** (uniqueness-backed indexes + property indexes on `.name`, `.programId`, `.systemName`, `.qualifiedName`, `.sourceFile`, `.schemaName`).
- **Node Counts by Label (Clean 217-Node Baseline):**
  `Variable: 145`, `Column: 14`, `Section: 12`, `Paragraph: 12`, `BusinessRule: 10`, `File: 6`, `System: 5`, `Program: 5`, `Table: 3`, `Copybook: 2`, `Enterprise: 1`, `View: 1`, `StoredProcedure: 1`.
- **Relationship Counts by Type (Clean 452-Edge Baseline):**
  `DEFINES: 169`, `CHILD_OF: 120`, `USES: 67`, `APPLIES: 20`, `HAS_COLUMN: 14`, `READS: 12`, `CALLS: 12`, `WRITES: 9`, `PERFORMS: 7`, `HAS_SYSTEM: 5`, `CONTAINS_PROGRAM: 5`, `INCLUDES: 5`, `CONTAINS: 5`, `REFERENCES: 2`.
- **Six Progressive Abstraction Levels (`queries.py`):** `enterprise` -> `system` -> `program` -> `section` -> `paragraph` -> `variable`, all driven dynamically by bounded parameterized Cypher queries with server-side `offset`/`limit`/`hasMore` and explicit `truncated` flags.

---

## 2. Live Scale Benchmarks (`1,000` / `5,000` / `10,000` Nodes)

**Dataset Disclosure:** Each benchmark tier retained the `217`-node semantically parsed COBOL+SQL banking baseline and appended synthetic `System`/`Program`/`Paragraph`/`Variable` clusters via batched `UNWIND/MERGE` so graph latency could be measured without falsifying COBOL parsing metrics (`verify_day2_3_4_6.py`).

| Target Tier | Exact Nodes | Exact Rels | Batched Ingest Time | Overview Cold (`20s` TTL miss) | Overview Warm (`20s` TTL hit) | Overview Payload | `truncated` Flag | Server Groups API (`6` groups) | Search (`limit=25`) | Impact (`prog:ACCTMGR`, depth `4`) |
|---:|---:|---:|---:|---:|---:|---:|---|---|---:|---:|
| **1,000** | `1,001` | `1,860` | `218.1 ms` | `100.4 ms` | `24.5 ms` | `40,058 B` | `false` (`lim=132`) | `98.3 ms` | `46.2 ms` | `237.3 ms` |
| **5,000** | `5,001` | `9,052` | `317.2 ms` | `53.2 ms` | `20.1 ms` | `46,676 B` | `true` (`lim=133`) | `26.6 ms` | `29.3 ms` | `125.3 ms` |
| **10,000** | `10,001` | `18,044` | `292.9 ms` | `38.8 ms` | `23.1 ms` | `47,967 B` | `true` (`lim=134`) | `24.9 ms` | `85.4 ms` | `189.7 ms` |

- **Observed OS Memory After `10,001`-Node Benchmark (`Get-Process`):**
  - Neo4j Java JVM (`PID 32952`): **`573 MB`** working set.
  - FastAPI Uvicorn (`PID 21324`): **`139.9 MB`** working set.
- **Scale Takeaways:**
  1. Payload size stays strictly bounded under **`~48 KB`** (`40–48 KB`) even at `10,001` nodes because `/api/graph/overview` paginates (`limit`/`offset`/`hasMore`), strips full source snippets from graph-list responses, and sets `truncated=true`.
  2. Server-side cross-page clustering (`GET /api/graph/groups?group_by=system`) computes accurate cross-page totals in **`24.9–98.3 ms`**, solving client-page-only compound grouping gaps.
  3. Bounded `ONE_HOP_EDGE_LIMIT = 500` in `impact.py` prevents combinatorial blowups while clearly reporting `impactData.truncated = true` to the UI.
