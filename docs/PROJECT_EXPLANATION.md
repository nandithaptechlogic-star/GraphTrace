# CogniVex — Project Explanation

## 1. Overall Architecture
CogniVex separates concerns into four cooperating layers:
1. **Java COBOL AST Parser (`parser/`):** A standalone Java 21 CLI wrapping ProLeap COBOL Parser (`v2.4.0`). It preprocesses copybooks, builds an Abstract Semantic Graph (ASG), and emits structured JSON with source file and line numbers.
2. **FastAPI Orchestrator (`backend/`):** Validates uploads, invokes the parser, merges entities into Neo4j idempotently, serves bounded read-only graph queries, computes upstream/downstream impact paths, and executes the 9-step grounded AI pipeline.
3. **Neo4j Knowledge Graph:** Stores enterprise entities with uniqueness constraints, property indexes, and strict separation between read-only exploration sessions (`neo4j.READ_ACCESS`) and ingestion write sessions.
4. **React + Cytoscape.js Explorer (`frontend/`):** Interactive graph workbench that loads bounded subgraphs on demand and overlays impact highlights, source snippets, and AI citations.

## 2. Multi-Source Ingestion & COBOL/SQL Parsing
- `backend/app/ingestion/project_ingestor.py` unifies five entry points (`Bundled Samples`, `.cbl/.cob/.cpy/.sql/.ddl` file upload, `webkitdirectory` local folder upload preserving `relativePath`, `POST /api/ingest/zip`, and shallow `git clone --depth 1` `POST /api/ingest/github`), enforcing extension allowlists, generated-directory exclusions (`node_modules`, `.git`, `target`, `dist`), 25 MB archive limits, ZIP-slip/symlink protection, and PAT token redaction.
- Format detection (`FIXED` vs. `TANDEM`) inspects columns 1–7 before invoking `cognivex-cobol-parser.jar` with multi-directory `--copybook-dir` flags.
- `CobolAstExporter.java` extracts `PROGRAM-ID`, `FILE-CONTROL` / `FD` files, `COPY` statements (`INCLUDES`), `DATA DIVISION` variables (`01`–`88` levels and `PIC` clauses), `PROCEDURE DIVISION` sections and paragraphs, `CALL`, `PERFORM`, `READ`/`WRITE`/`REWRITE`, and explicit `IF`/`EVALUATE` conditions as `BusinessRule` nodes.
- Malformed files (such as `samples/edge_cases/MALFORMED.cbl`) fail syntax validation cleanly with exact line/column error messages. Embedded `EXEC SQL` / `EXEC CICS` blocks (such as `samples/edge_cases/SQLDIALECT.cbl`) are explicitly flagged under `unsupportedConstructs`, while `sql_parser.extract_sql_table_ops` safely links recognized `EXEC SQL` table reads/writes (`relationshipOrigin='cobol_exec_sql'`) to ingested `:Table` nodes.
- `backend/app/ingestion/sql_parser.py` and `sql_ingestor.py` extract SQL DDL `Table`, `Column`, primary keys, `REFERENCES` foreign keys, indexes, `View`, and `StoredProcedure` definitions (`relationshipOrigin='declared_ddl'`).

## 3. Knowledge Graph Schema & Scalability
- **Node Types:** `Enterprise`, `System`, `Program`, `Section`, `Paragraph`, `Variable`, `Copybook`, `File`, `Table`, `Column`, `View`, `StoredProcedure`, `BusinessRule`.
- **Relationships:** `HAS_SYSTEM`, `CONTAINS_PROGRAM`, `CONTAINS`, `DEFINES`, `CHILD_OF`, `CALLS`, `PERFORMS`, `INCLUDES`, `READS`, `WRITES`, `USES`, `APPLIES`, `HAS_COLUMN`, `REFERENCES`.
- COBOL `Section` and `Paragraph` nodes carry `cobolKind` (`COBOL_SECTION` / `COBOL_PARAGRAPH`) so execution units are never conflated with conventional functions.
- Shared physical datasets (e.g., `LOANLEDG.DAT` written by `ACCTMGR` and read by `RPTGEN`) merge on a canonical `file:<PHYSICAL_NAME>` ID, exposing cross-program data coupling.
- Ingestion uses batched transactional `UNWIND $rows` `MERGE` queries (`ingest_parsed_program`, `ingest_parsed_sql`), and re-ingesting a program removes its previously owned children before merging updated nodes, preventing accidental duplication.

## 4. Progressive Abstraction, Themes & Graph Export
To keep subgraphs fast even when Neo4j stores 10,000+ nodes, `GET /api/graph/overview` omits multi-line source snippets (`include_heavy=False`), caches reads for 20 seconds, and scopes queries to six progressive levels (`enterprise`, `system`, `program`, `section`, `paragraph`, `variable`) with explicit `offset`, `limit`, `hasMore`, and `nextOffset` pagination. Users can switch cleanly between persisted **Light** and **Dark** themes (`localStorage` + no-flash boot script), filter node/relationship types, double-click to lazy-expand neighbors, inspect full provenance/source snippets in the right inspector, and export any active graph view as **JSON**, **CSV**, **PNG**, or **SVG**.

## 5. Dependency & Change-Impact Analysis
`backend/app/graph/impact.py` runs a depth-bounded breadth-first traversal (`max_depth <= GRAPH_MAX_DEPTH`, `ONE_HOP_EDGE_LIMIT = 500`) in `upstream`, `downstream`, or `both` directions:
- Tracks shortest hop distance to classify `direct` (`1` hop) vs. `indirect` (`2+` hops) impact.
- Deduplicates impacted entities while preserving up to 5 distinct paths with edge evidence (`sourceFile`, `startLine`, `evidence`).
- Terminates safely when encountering cycles and flags `cycleDetected: true`.
- Includes an explicit static-analysis disclaimer noting that structural dependencies do not prove a runtime failure will occur.

## 6. Safe Natural-Language Query Pipeline
`backend/app/ai/pipeline.py` enforces a 9-step controlled flow:
1. Validate user input length and reject mutation/out-of-scope requests (`DELETE`, `DROP`, off-topic prompts).
2. Identify query intent (`landscape_overview`, `program_dependencies`, `multi_hop_impact`, `program_summary`, `file_dependencies`, `database_schema`, `copybook_usage`, `business_rules`, `variable_usage`).
3. Resolve referenced entities against live Neo4j nodes.
4. Select one of 10 approved, parameterized, read-only Cypher templates (`APPROVED_TEMPLATES`). Arbitrary LLM-generated Cypher is never executed.
5. Execute the bounded query via `READ_ACCESS` and collect provenance citations.
6. Synthesize a plain-English answer via `AIProvider` (`OllamaProvider`, `GeminiProvider`, or `OpenAICompatibleProvider`) strictly from the retrieved JSON evidence.
7. If the AI service is offline, disabled, or times out, fall back to a deterministic graph-grounded summary while keeping all core graph exploration operational.

## 7. Security, Local Backup & Deployment
- **Security:** Separate `NEO4J_READ_*` / `NEO4J_WRITE_*` credentials, Bolt `READ_ACCESS` enforcement on read queries, optional `X-Ingest-Key` protection on ingestion endpoints, sliding-window IP rate limiting (`RateLimitAndSecurityMiddleware`), CORS allowlisting, and HTTP security headers.
- **Local Backup:** Runs independently on Windows 11 via `start-local.ps1` using local Neo4j 5.26, FastAPI, Vite, and optional local Ollama (`qwen2.5-coder:7b`).
- **Public Deployment:** Packaged in `infra/Dockerfile`, `infra/docker-compose.yml`, `infra/render.yaml`, and `frontend/vercel.json` for Neo4j AuraDB Free + container hosting without relying on the developer's machine.
