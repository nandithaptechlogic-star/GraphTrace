# CogniVex — Multi-Source Graph Isolation & Structural Validation

**Total Combined Live Neo4j Graph Verified:** **`6,939` nodes, `7,924` edges** across 4 isolated datasets  
**Verified Zero Cross-Project Edges (`cross_project_edges == []`)**

---

## 1. Namespace Isolation Issue Found & Architectural Fix Applied

- **Pre-Task Isolation Gap:** Prior to this stress test (`2900389` / `7f38a1d`), `sql_ingestor.py` constructed node IDs (`table:{schema}.{name}`, `view:...`, `sproc:...`, `col:...`) without a project prefix, and `queries.py` / `api/ai.py` had no `project` scoping parameter—meaning colliding schema/module names across projects would merge or contaminate views and AI answers.
- **Smallest Safe Solution Implemented:**
  1. Scoped SQL node IDs (`sql_ingestor.py`, `mariadb_ingestor.py`) and code AST node IDs (`code_ingestor.py`) by uppercased `projectName` (`{kind}:{PROJECT}:{ident}`) while keeping `projectName = None` compatible with the preserved `217`-node bundled COBOL baseline.
  2. Added `project` query scoping on `/api/graph/stats`, `/api/graph/overview` (`system_id`), `/api/graph/search` (`system_id`), and `/api/ai/query` (`project`).
  3. Added Neo4j uniqueness constraints and `.name` indexes in `schema.py` for `Trigger`, `Application`, `Module`, `Class`, `Function`, and `Endpoint`.

---

## 2. Dataset Partition & Preservation Evidence

| Dataset / Namespace | Ingestion Mechanism | Nodes | Edges | Node Labels Represented | Status |
|---|---|---:|---:|---|---|
| **Bundled COBOL + Banking DDL Baseline** | `samples/` (`BANKING_CORE`, `LOAN-ORIGINATION`, etc.) | `217` | `452` | `Enterprise`, `System`, `Program`, `Section`, `Paragraph`, `Variable`, `Copybook`, `File`, `Table`, `Column`, `View`, `StoredProcedure`, `BusinessRule` | **PASS (Preserved Untouched)** |
| **`CODEGRAPH-GITHUB`** | `POST /api/ingest/github` | `6,190` | `6,717` | `System`, `Module`, `Class`, `Function`, `Variable` | **PASS (`368` unsupported files honestly skipped)** |
| **`AEGIS-NODE`** | `POST /api/ingest/zip` (`aegis_node_from_desktop.zip`) | `458` | `656` | `System`, `Module`, `Class`, `Function`, `Endpoint`, `Variable`, `Table`, `Column` | **PASS (`28` non-code/config files skipped)** |
| **`CERAMICSTUDIO-DATABASE`** | `POST /api/ingest/mariadb` (Read-Only) | `74` | `96` | `System`, `Table`, `Column`, `View`, `StoredProcedure`, `Trigger` | **PASS (MariaDB untouched)** |
| **Combined Live Neo4j Total** | All 4 simultaneously in Neo4j `5.26.0` | **`6,939`** | **`7,924`** | Cross-project edges = **`0`** (`Cross-project edges: []`) | **PASS** |

---

## 3. Graph Navigation, Exploration & Failure Matrix

- **Bounded Subgraph Rendering (Live Chromium Verified):**
  - Initial `All Systems`: `118 nodes • 168 edges (of 6939 in Neo4j)`.
  - `CODEGRAPH-GITHUB` (`6,190` nodes in DB): `2. System` loaded **`81 nodes • 147 edges`**, `3. Program` **`98 nodes • 92 edges`**, `5. Paragraph` **`140 nodes • 0 edges`**.
  - `AEGIS-NODE`: `2. System` loaded **`42 nodes • 66 edges`**.
  - `CERAMICSTUDIO-DATABASE`: `2. System` **`18 nodes • 40 edges`**, `6. Variable` **`66 nodes • 56 edges`** (`Column` hierarchy).
  - `LOAN-ORIGINATION` (COBOL): **`7 nodes • 9 edges`** intact after all 3 external ingestions.
- **Failure Handling Verified:**
  - `Projects\aegisnode\aegisnode.zip` (`> 25 MB` / `14,760` entries): rejected cleanly (`HTTP 400`).
  - Corrupt ZIP / empty upload / unsupported extension: rejected cleanly (`HTTP 400` / per-file `status="error"`).
  - Inaccessible / SSRF GitHub URL: rejected (`HTTP 400`, `GIT_TERMINAL_PROMPT=0`).
  - MariaDB invalid credentials & missing DB: rejected (`HTTP 400`) with password scrubbed (`pwRedacted: true`).
  - Malformed Python syntax fixture (`crates/codegraph-python/tests/fixtures/malformed.py`): reported line-specific `SyntaxError` without aborting batch.
  - Automated unit test: `test_project_namespace_isolation_and_scoped_queries` in `backend/tests/test_multi_source_isolation.py`.
