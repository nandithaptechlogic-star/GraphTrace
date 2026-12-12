# CogniVex — Requirements Traceability & Technology Decisions (Day 1)

## 1. Official PS-1 & Proposal Analysis

### Official PS-1 Requirements (UNISYS / PS 01 — Intelligent Knowledge Graph Visualization)
1. **R1 — Clear, interactive graph views**: Present complex knowledge graphs cleanly without dumping thousands of unreadable nodes at once.
2. **R2 — Natural-language exploration**: Answer plain-English questions (program dependencies, business rules related to tables/files, field/variable modification impact) without requiring Cypher knowledge.
3. **R3 — Multiple abstraction levels**: Navigate from Enterprise / Application architecture down to Programs, Sections, Paragraphs, and Variables (plus Files/Tables and Business Rules).
4. **R4 — Smart graph navigation**: Search, filter, group, zoom, pan, and progressively expand relationships.
5. **R5 — AI-powered insights**: Summarize relationships, explain dependencies, and highlight potential change impacts grounded strictly in graph evidence.
6. **R6 — Visual impact analysis**: Select any component and visualize upstream and downstream dependencies with cycles, multiple paths, and depth bounds.
7. **R7 — Live Neo4j integration**: Connect to a live Neo4j graph database and dynamically retrieve nodes, relationships, and provenance.
8. **R8 — Real COBOL ingestion & provenance**: Parse actual COBOL source files and copybooks, preserve file/line provenance, handle unsupported/malformed syntax honestly, and support repeatable idempotent ingestion.
9. **R9 — Safety, reliability & failure handling**: No arbitrary LLM-generated Cypher execution; approved parameterized read-only templates only; separate restricted ingestion write access; core graph explorer works even when AI is unavailable.

### Proposal vs. Official PS-1 Gap Resolution
| Area | Supplied Proposal | Official PS-1 / Engineering Requirement | Resolution in CogniVex |
|---|---|---|---|
| COBOL execution units | Uses generic `Function` (`Program -DEFINES-> Function`) | Preserve COBOL semantics: `Section` and `Paragraph` are not conventional functions | Model `Section` and `Paragraph` explicitly as COBOL nodes; support drilling down from System -> Program -> Section -> Paragraph -> Variable |
| AI Querying | Mentions "Text-to-Cypher" | Never execute arbitrary LLM-generated Cypher against Neo4j | Use AI/rule-based Intent + Entity resolution -> strict validation -> **approved parameterized read-only Cypher templates** -> grounded explanation |
| Graph loading | Mentions Neo4j integration | Must avoid overwhelming browser with thousands of nodes; also support connecting to existing Neo4j | Bounded queries, progressive abstraction levels, lazy neighborhood expansion, pagination/limits, plus live Neo4j connection & ingestion |
| COBOL parsing | Mentions "validated ingestion pipeline" | Must use real COBOL parser, not keyword-only regex | Use **ProLeap COBOL Parser (ANTLR4-based Java AST parser)** + bounded structural fallback diagnostics for unsupported/malformed syntax |

---

## 2. Technology Evaluation & Decisions

### Frontend: React 18 + TypeScript + Vite (vs. Vue / Next.js)
- **Selected**: React + TypeScript + Vite.
- **Why**: Matches proposal, strong TypeScript typing for graph schemas/API contracts, first-class Cytoscape.js integration, fast static bundle suitable for Vercel/Netlify/Cloudflare Pages or FastAPI static serving without SSR server overhead.

### Graph Visualization: Cytoscape.js (vs. AntV G6, Sigma.js, D3)
- **Selected**: Cytoscape.js (with `cytoscape-dagre` / `fcose` or cose-bilkent / breadthfirst layouts).
- **Comparison**:
  - *D3*: Low-level SVG/Canvas primitives; high custom effort for compound nodes, incremental expand/collapse, edge-arrow styling, and graph selection state.
  - *Sigma.js*: High WebGL throughput for 50k+ nodes, but weak support for compound/grouped hierarchies (System -> Program -> Section), rich edge labels, and curved multi-edges.
  - *AntV G6*: Powerful, but heavier bundle and less idiomatic TypeScript ergonomics in React than Cytoscape.js.
  - *Cytoscape.js*: Built-in compound nodes (ideal for progressive abstraction & grouping), directed edge arrows, CSS-like declarative stylesheets for upstream/downstream impact highlighting, zoom/pan, and smooth performance for bounded subgraphs (50–500 nodes via lazy loading).

### Backend: Python FastAPI (vs. Node.js / Express)
- **Selected**: Python 3.14 + FastAPI + Pydantic v2.
- **Why**: Official `neo4j` Python driver, strict Pydantic request/response schemas, async HTTP calls to Ollama/hosted LLMs, easy subprocess orchestration of the ProLeap Java parser CLI, automatic OpenAPI docs.

### Graph Database: Neo4j Community 5.26 LTS (Local) + Neo4j AuraDB Free (Public)
- **Comparison**: Evaluated Neo4j vs. Memgraph vs. Kuzu vs. NetworkX.
- **Selected**: **Neo4j 5.26 LTS** (running natively on Windows 11 with installed OpenJDK 21 locally; Neo4j AuraDB Free for cloud).
- **Why**: Directly required by PS-1 ("Live Neo4j integration"); supports native Cypher path traversal, uniqueness constraints, full-text/property indexes, and role-based read-only vs. write credentials.

### COBOL Parser: ProLeap COBOL Parser (`io.github.uwol:proleap-cobol-parser:2.4.0`)
- **Comparison**: Evaluated ProLeap (ANTLR4 COBOL-85 AST + copybook preprocessor), custom regex/keyword parser, and GnuCOBOL (`cobc`).
- **Selected**: **ProLeap COBOL Parser** packaged as a standalone Java 21 CLI (`parser/`) emitting normalized JSON AST + provenance (file, startLine, endLine, copybooks, variables, sections, paragraphs, CALL, PERFORM, file I/O, conditional rules) + explicit parse error/warning diagnostics.
- **Limitation acknowledged**: ProLeap targets ANSI/IBM COBOL-85 fixed/free format; dialect extensions like embedded `EXEC CICS` or `EXEC SQL` can fail full AST parsing unless preprocessed or flagged—our pipeline reports those honestly rather than faking extraction.

### AI Integration: Provider-Independent Adapter (Ollama Local + OpenAI-Compatible / Gemini Hosted)
- **Local Benchmark (13th Gen Intel i7-13620H, 16 GB RAM, Intel UHD Graphics — CPU/integrated inference)**:
  - `qwen2.5-coder:7b` via Ollama (`http://127.0.0.1:11434`): Cold-start JSON structured response completed in **19.47 s**.
  - Note: Local CPU inference is viable for local backup, while hosted API providers (Gemini / OpenAI-compatible) provide low-latency public deployment without depending on the user's laptop.
- **Safety Rule**: LLM is strictly limited to (a) structured intent/entity JSON extraction (with deterministic fallback) and (b) natural-language synthesis strictly grounded in retrieved Neo4j evidence. Arbitrary Cypher execution is blocked.
