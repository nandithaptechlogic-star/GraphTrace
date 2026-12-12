# CogniVex — Competitive Gap Analysis

**Note on Reference Inputs:** No external competitor screenshots were present in the workspace, `.user_uploaded/`, or user download folders (verified across all local directories; the 9 `.webp` files in `Downloads` and `.user_uploaded/` are the 9 official PS-1 brief screenshots, and `.pptx` is the original Team CogniVex CODERED'26 proposal). Therefore, no unverified competitor UI claims are invented; this analysis evaluates CogniVex objectively against the standard competitive capability dimensions specified in Section 10.

---

| Capability Dimension | CogniVex Current State | Competitive Position | Gap & Recommended Action |
|---|---|---|---|
| **COBOL AST Parsing & Copybooks** | ProLeap 2.4.0 ANTLR4 parser + copybook expansion + `IF`/`EVALUATE` rules | **Stronger** (against generic regex or JS/Python-only tools) | Add `EXEC SQL` / `EXEC CICS` structured statement extraction and cross-folder copybook resolution |
| **Multi-Language Coverage (Functions & Classes)** | COBOL-only (`.cbl`, `.cob`, `.cpy`) | **Weaker** | Add multi-language AST analyzers (Python `ast`, JS/TS TypeScript compiler/tree-sitter, Java) mapping `Module`/`Class`/`Function` nodes into the same Neo4j graph |
| **GitHub URL / ZIP / Folder Ingestion** | Single/multi-file COBOL upload + bundled samples only | **Not Yet Implemented** | Add GitHub repo URL cloning (public/private token), ZIP upload (with ZIP-slip guard), and folder upload (`webkitdirectory`) |
| **Database Schema (SQL DDL) Ingestion** | COBOL `FD` files only; no SQL DDL parser | **Not Yet Implemented** | Add SQL DDL parser extracting `Table`, `Column`, `PrimaryKey`, `ForeignKey` (`REFERENCES`), and `StoredProcedure` |
| **Neo4j Graph Construction & Provenance** | 8 constrained node labels, 10 edge types, idempotent `MERGE`, line provenance | **Comparable / Strong** | Add `Repository` / `Commit` / `Application` metadata nodes and batch `UNWIND` ingestion for large repos |
| **Interactive Graph & Visual Grouping** | Cytoscape.js with 3 layouts, 8 shapes/colors, System/Program compound groups | **Comparable** | Fix Level-6 high-density layout clipping, add focus/neighborhood search-first mode, and add Dark Theme |
| **Large-Graph Navigation (1,000s–10,000s nodes)** | Bounded queries (`GRAPH_MAX_NODES=200`), 6 abstraction levels, lazy expand | **Partially Implemented** | Remove full-table `RETURN ... LIMIT` bottlenecks on `variable` level; add server-side pagination, neighborhood-first loading, and batch `UNWIND` ingest |
| **Natural-Language Exploration & GraphRAG** | Approved read-only Cypher templates + Ollama/Gemini/OpenAI synthesis + deterministic fallback | **Stronger on Safety** (zero arbitrary Cypher execution) / **Weaker on Broad Repo Q&A** | Add semantic/hybrid entity ranking + multi-hop GraphRAG context assembly for broader architecture questions |
| **Enterprise Impact Analysis** | Upstream/downstream BFS with direct/indirect hops, multi-path evidence, cycle detection, static disclaimer | **Strong** | Add visual path-trace table and exportable impact report |
| **Export (Graph & Reports)** | None | **Not Yet Implemented** | Add PNG/SVG canvas export (`cy.png`/`cy.svg`), JSON/CSV subgraph & impact export |
