# CogniVex — Project Explanation

## 1. Overall Architecture
CogniVex separates concerns into four cooperating layers:
1. **Java COBOL AST Parser (`parser/`):** A standalone Java 21 CLI wrapping ProLeap COBOL Parser (`v2.4.0`). It preprocesses copybooks, builds an Abstract Semantic Graph (ASG), and emits structured JSON with source file and line numbers.
2. **FastAPI Orchestrator (`backend/`):** Validates uploads, invokes the parser, merges entities into Neo4j idempotently, serves bounded read-only graph queries, computes upstream/downstream impact paths, and executes the 9-step grounded AI pipeline.
3. **Neo4j Knowledge Graph:** Stores enterprise entities with uniqueness constraints, property indexes, and strict separation between read-only exploration sessions (`neo4j.READ_ACCESS`) and ingestion write sessions.
4. **React + Cytoscape.js Explorer (`frontend/`):** Interactive graph workbench that loads bounded subgraphs on demand and overlays impact highlights, source snippets, and AI citations.

## 2. COBOL Parsing & Source Ingestion
- Files are validated in `backend/app/ingestion/parser_service.py` for allowed extensions (`.cbl`, `.cob`, `.cpy`), non-empty content, and size bounds (`COBOL_MAX_FILE_BYTES`).
- Format detection (`FIXED` vs. `TANDEM`) inspects columns 1–7 before invoking `cognivex-cobol-parser.jar`.
- `CobolAstExporter.java` extracts `PROGRAM-ID`, `FILE-CONTROL` / `FD` files, `DATA DIVISION` variables (`01`–`88` levels and `PIC` clauses), `PROCEDURE DIVISION` sections and paragraphs, `CALL`, `PERFORM`, `READ`/`WRITE`/`REWRITE`, and explicit `IF`/`EVALUATE` conditions as `BusinessRule` nodes.
- Malformed files (such as `samples/edge_cases/MALFORMED.cbl`) fail syntax validation cleanly with exact line/column error messages. Embedded `EXEC SQL` / `EXEC CICS` blocks (such as `samples/edge_cases/SQLDIALECT.cbl`) are explicitly flagged under `unsupportedConstructs` instead of fabricating decomposition.

## 3. Knowledge Graph Schema & COBOL Semantics
- **Node Types:** `Enterprise`, `System`, `Program`, `Section`, `Paragraph`, `Variable`, `File`, `BusinessRule`.
- **Relationships:** `HAS_SYSTEM`, `CONTAINS_PROGRAM`, `DEFINES`, `CHILD_OF`, `CALLS`, `PERFORMS`, `READS`, `WRITES`, `USES`, `APPLIES`.
- COBOL `Section` and `Paragraph` nodes carry `cobolKind` (`COBOL_SECTION` / `COBOL_PARAGRAPH`) so execution units are never conflated with conventional functions.
- Shared physical datasets (e.g., `LOANLEDG.DAT` written by `ACCTMGR` and read by `RPTGEN`) merge on a canonical `file:<PHYSICAL_NAME>` ID, exposing cross-program data coupling.
- Re-ingesting a program removes its previously owned `Section`, `Paragraph`, `Variable`, and `BusinessRule` children before merging updated nodes, preventing accidental duplication.

## 4. Progressive Abstraction & Visualization
To avoid overwhelming users with hundreds of nodes at once, `GET /api/graph/overview` scopes queries to six progressive levels (`enterprise`, `system`, `program`, `section`, `paragraph`, `variable`) capped at `GRAPH_MAX_NODES`. Users can filter by entity/relationship type, search by substring, or double-click any node to lazy-load its immediate neighbors (`GET /api/graph/expand/{node_id}`).

## 5. Dependency & Change-Impact Analysis
`backend/app/graph/impact.py` runs a depth-bounded breadth-first traversal (`max_depth <= GRAPH_MAX_DEPTH`) in `upstream`, `downstream`, or `both` directions:
- Tracks shortest hop distance to classify `direct` (`1` hop) vs. `indirect` (`2+` hops) impact.
- Deduplicates impacted entities while preserving up to 5 distinct paths with edge evidence (`sourceFile`, `startLine`, `evidence`).
- Terminates safely when encountering cycles and flags `cycleDetected: true`.
- Includes an explicit static-analysis disclaimer noting that structural dependencies do not prove a runtime failure will occur.

## 6. Safe Natural-Language Query Pipeline
`backend/app/ai/pipeline.py` enforces a 9-step controlled flow:
1. Validate user input length and reject mutation/out-of-scope requests (`DELETE`, `DROP`, off-topic prompts).
2. Identify query intent (`program_dependencies`, `program_summary`, `file_dependencies`, `business_rules`, `variable_usage`, `landscape_overview`).
3. Resolve referenced entities against live Neo4j nodes.
4. Select an approved, parameterized, read-only Cypher template (`APPROVED_TEMPLATES`). Arbitrary LLM-generated Cypher is never executed.
5. Execute the bounded query via `READ_ACCESS` and collect provenance citations.
6. Synthesize a plain-English answer via `AIProvider` (`OllamaProvider`, `GeminiProvider`, or `OpenAICompatibleProvider`) strictly from the retrieved JSON evidence.
7. If the AI service is offline, disabled, or times out, fall back to a deterministic graph-grounded summary while keeping all core graph exploration operational.

## 7. Security, Local Backup & Deployment
- **Security:** Separate `NEO4J_READ_*` / `NEO4J_WRITE_*` credentials, Bolt `READ_ACCESS` enforcement on read queries, optional `X-Ingest-Key` protection on ingestion endpoints, sliding-window IP rate limiting (`RateLimitAndSecurityMiddleware`), CORS allowlisting, and HTTP security headers.
- **Local Backup:** Runs independently on Windows 11 via `start-local.ps1` using local Neo4j 5.26, FastAPI, Vite, and optional local Ollama (`qwen2.5-coder:7b`).
- **Public Deployment:** Packaged in `infra/Dockerfile`, `infra/docker-compose.yml`, `infra/render.yaml`, and `frontend/vercel.json` for Neo4j AuraDB Free + container hosting without relying on the developer's machine.
