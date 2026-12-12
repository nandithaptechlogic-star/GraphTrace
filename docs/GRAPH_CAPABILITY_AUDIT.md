# CogniVex — Knowledge Graph & Large-Graph Capability Audit

**Audit Scope:** Live Neo4j `5.26.0` schema/data inspection (`SHOW CONSTRAINTS`, `SHOW INDEXES`, node/relationship queries) and live endpoint latency/payload benchmarking (`task-455`).

---

## 1. Current Neo4j Graph Inventory (Observed Live)

- **Total Nodes:** `195`
- **Total Relationships:** `420`
- **Active Uniqueness Constraints:** `8` (`Enterprise.id`, `System.id`, `Program.id`, `Section.id`, `Paragraph.id`, `Variable.id`, `File.id`, `BusinessRule.id`)
- **Active Indexes:** `16` total (8 constraint-backed range indexes + 6 property `name` range indexes + 2 Neo4j lookup indexes)
- **Unresolved / Orphan Nodes (`referenced_external` or degree 0):** `0` (all 5 sample programs and 6 physical/logical files resolve cleanly)

### Counts by Node Label & Relationship Type
- **Nodes:** `Variable` (`145`), `Section` (`12`), `Paragraph` (`12`), `BusinessRule` (`10`), `File` (`6`), `Program` (`5`), `System` (`4`), `Enterprise` (`1`).
- **Relationships:** `DEFINES` (`169`), `CHILD_OF` (`120`), `USES` (`67`), `APPLIES` (`20`), `CALLS` (`12`), `READS` (`8`), `WRITES` (`8`), `PERFORMS` (`7`), `CONTAINS_PROGRAM` (`5`), `HAS_SYSTEM` (`4`).

### Semantic & Provenance Assessment
- **Interconnectedness:** Genuine multi-program architecture — `BATCHSET` calls `ACCTMGR` and `RPTGEN`; `ACCTMGR` calls `RATECALC` and `AUDITLOG`; `ACCTMGR` writes `LOANLEDG.DAT` which `RPTGEN` reads; `RATECALC` and `RPTGEN` call `AUDITLOG`.
- **COBOL Semantics:** `Section` and `Paragraph` nodes carry `cobolKind` (`COBOL_SECTION` / `COBOL_PARAGRAPH`) rather than pretending to be conventional functions.
- **Provenance:** Programs carry `sourceFile`, `lineCount`, `sha256`, `extractionMethod` (`proleap-cobol-parser:2.4.0`), `validationStatus`; Sections, Paragraphs, Variables, Rules, and edges carry `sourceFile`, `startLine`, `endLine` (note: line numbers on copybook-bearing files reflect ProLeap's copybook-expanded buffer, mitigated by storing `snippet` text).
- **Missing Entity Kinds for Multi-Repo / DB Scope:** Currently lacks `Repository`, `FileModule`/`Class`/`Function` (for non-COBOL languages), `Copybook` (expanded inline into `Variable` nodes without a separate `Copybook` node), and `DatabaseTable`/`Column`/`StoredProcedure` (from SQL DDL).

---

## 2. Large-Graph Scalability & Bottleneck Audit

### Live Measured Latency & Payload Sizes (5 Programs, 195 Nodes, 420 Edges)

| Endpoint | Latency | Response Payload | Nodes / Edges | Truncated? |
|---|---|---|---|---|
| `GET /api/graph/stats` | `78.9 ms` | `324 B` | — | — |
| `GET /api/graph/overview?level=enterprise&limit=200` | `5.5 ms` | `1.6 KB` | 5 / 4 | `False` |
| `GET /api/graph/overview?level=system&limit=200` | `25.9 ms` | `9.9 KB` | 15 / 19 | `False` |
| `GET /api/graph/overview?level=program&limit=200` | `13.8 ms` | `19.3 KB` | 21 / 24 | `False` |
| `GET /api/graph/overview?level=section&limit=200` | `36.5 ms` | `26.9 KB` | 29 / 24 | `False` |
| `GET /api/graph/overview?level=paragraph&limit=200` | `12.1 ms` | `35.6 KB` | 39 / 31 | `False` |
| `GET /api/graph/overview?level=variable&limit=200` | `57.8 ms` | `117.3 KB` | 161 / 187 | `False` |
| `GET /api/impact/prog:ACCTMGR?direction=both&max_depth=5` | `116.7 ms` | `338.4 KB` | 143 / 314 | `False` |

### Scalability Assessment for Large Repositories (1,000s–10,000s of Nodes)

| Capability | Current Status | Bottleneck / Gap at Enterprise Scale |
|---|---|---|
| Enterprise & System overview | **PASS** | Scales well when systems number `< 200`; needs aggregate edge counts (`CALLS` rollup between Systems) for 500+ programs |
| Bounded queries (`GRAPH_MAX_NODES=200`) | **PARTIAL** | Prevents browser crash, **but** `overview` queries have no `SKIP`/cursor pagination (`LIMIT` always returns the first N rows alphabetically/arbitrarily) |
| Payload efficiency | **FAIL at Scale** | `338.4 KB` for just `143` nodes on `/api/impact` because `_serialize_node` includes full multi-line `snippet` strings and raw properties on every graph node in list responses |
| Ingestion throughput | **FAIL at Scale** | `graph_ingestor.py` runs hundreds of individual `session.run(...)` calls per COBOL file instead of batched `UNWIND` queries; ingesting 500 programs would execute ~50,000+ sequential round-trips |
| Frontend rendering at Level 6 | **PARTIAL** | `161` nodes in Dagre/Group-by-Program already causes vertical/horizontal label compression and clipping |
| Impact BFS (`impact.py`) | **PARTIAL** | Capped at `300` rows per hop (`_fetch_one_hop` `LIMIT 300`); on hub nodes with >300 dependents (e.g., an enterprise logger or core table), silent truncation occurs inside `_fetch_one_hop` before `truncated` is even flagged |
