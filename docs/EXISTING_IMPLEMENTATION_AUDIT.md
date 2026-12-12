# CogniVex — Existing Implementation Audit

**Audit Date:** 2026-12-13  
**Mode:** Audit-Only (Zero code modifications made during audit)  
**Requirements Precedence Audited Against:** Official PS-1 Screenshots (`codered26.xyz/tracks/track-5/problems/ps-1`, 9 slides) → Original Team CogniVex CODERED'26 PPT (7 slides) → Verified Product Requirements.

---

## 1. Repository & Runtime Inventory

| Layer | Actual Implementation Inspected | Runtime / Version Verified |
|---|---|---|
| **Frontend** | `frontend/src/App.tsx`, `GraphCanvas.tsx`, `SidebarControls.tsx`, `RightInspector.tsx`, `IngestModal.tsx`, `Neo4jStatusModal.tsx`, `api/client.ts`, `types/graph.ts`, `index.css` | React `18.3.1`, TypeScript `5.6.3`, Vite `6.4.6`, Cytoscape.js `3.30.4` (`cytoscape-dagre` `2.5.0`) |
| **Backend** | `backend/app/main.py`, `config.py`, `security.py`, `api/{ingest,graph,impact,ai}.py`, `db/{neo4j_client,schema}.py`, `ingestion/{parser_service,graph_ingestor}.py`, `graph/{queries,impact}.py`, `ai/{providers,pipeline}.py` | Python `3.14.3`, FastAPI `0.141.1`, `neo4j` driver `6.4.1`, `httpx` `0.28.1` |
| **COBOL Parser** | `parser/pom.xml`, `parser/src/main/java/com/cognivex/parser/CobolAstExporter.java`, `parser/src/main/resources/log4j2.xml` | OpenJDK `21.0.11`, Maven `3.9.9`, ProLeap `v2.4.0` (shaded fat JAR) |
| **Graph Database** | Local `.local-services/neo4j-community-5.26.0` | Neo4j Community `5.26.0` on Bolt `127.0.0.1:7687` |
| **AI Runtime** | Local Ollama + hosted adapters (`GeminiProvider`, `OpenAICompatibleProvider`) | Ollama `qwen2.5-coder:7b` on `127.0.0.1:11434` (CPU/iGPU, 16 GB RAM) |
| **Deployment** | `infra/Dockerfile`, `infra/docker-compose.yml`, `infra/render.yaml`, `frontend/vercel.json`, `start-local.ps1`, `stop-local.ps1` | Local backup verified; public deployment **BLOCKED** (no external cloud/AuraDB credentials on machine) |

---

## 2. Architecture & Data Flow Trace (Frontend → Backend → Neo4j)

1. **COBOL Ingestion:** `IngestModal.tsx` posts to `POST /api/ingest/samples` or `/api/ingest/files`. `ingest.py` validates extension/size, saves uploads flat in a temp directory, invokes `java -jar cognivex-cobol-parser.jar` (`CobolAstExporter.java`), and `graph_ingestor.py` runs `MERGE` Cypher via `db_manager.write_session()` (`WRITE_ACCESS`).
2. **Graph Exploration:** `App.tsx` calls `/api/graph/stats`, `/api/graph/overview?level=...`, `/api/graph/connection`, `/api/graph/search`, `/api/graph/expand/{id}`, and `/api/graph/node/{id}`. `queries.py` executes parameterized Cypher via `db_manager.read_session()` (`READ_ACCESS`) capped by `GRAPH_MAX_NODES=200`.
3. **Impact Analysis:** `RightInspector.tsx` calls `GET /api/impact/{id}?direction=...&max_depth=...`. `impact.py` executes hop-by-hop `READ_ACCESS` BFS with cycle detection and returns `upstream`, `downstream`, paths, and `subgraph`.
4. **AI Exploration:** Top bar / AI tab posts to `POST /api/ai/query`. `pipeline.py` detects intent via regex/keywords, resolves entities in Neo4j, runs an approved template, and synthesizes text via `OllamaProvider` (60s timeout) with deterministic fallback.

---

## 3. Critical Architectural & Functional Gaps Identified

1. **Missing Project Input Channels:** No GitHub URL ingestion, no ZIP upload, no local folder tree ingestion, no SQL DDL / database schema parser, and no multi-language (Python/JS/TS/Java) AST parsing.
2. **NL AI Pipeline Routing & Latency Defects:**
   - Broad architecture questions (`"What are the main applications in this repository?"`, `"Explain this application's structure."`) fail to route to `landscape_overview`.
   - Program-to-file questions (`"Which files does ACCTMGR read and write?"`) return `insufficient_evidence` because `FILE_DEPENDENCIES` only filters on `File` entities.
   - Multi-hop indirect impact questions (`"Which components are indirectly affected if AUDITLOG changes?"`) run 1-hop Cypher instead of `analyze_impact()`.
   - Local `qwen2.5-coder:7b` CPU inference frequently hits the 60s timeout (`3/8` live queries fell back to deterministic mode).
3. **UI/UX, Theme & Export Gaps:**
   - **No Dark Theme** or theme toggle (`index.css` is light-only; Cytoscape colors are hardcoded for light canvas).
   - **No Graph Export** (PNG/SVG/JSON/CSV).
   - **Mobile Header Clipping (`390x844`):** Top bar fails to wrap, shrinking the NL input to ~18px and clipping `Ingest COBOL` off-screen.
   - **Empty Search & Dense Graph Usability:** Gibberish search returns blank canvas with zero feedback; Level 6 (`Variable`) clips in Dagre/Group-by-Program.
4. **Large-Graph Bottlenecks:** Full `snippet` strings inflate `/api/impact` payloads (`338.4 KB` for 143 nodes); `graph_ingestor.py` issues sequential per-entity Cypher queries instead of batched `UNWIND`; no pagination on `overview`.
5. **Security & Deployment:**
   - Local Neo4j Community uses single `neo4j` user for both `READ_USER` and `WRITE_USER` (Bolt `READ_ACCESS` mode protects read sessions, while true DB-level RBAC requires Aura/Enterprise).
   - No `tests/test_day7` or frontend automated tests exist; public cloud deployment is unverified/blocked without external credentials.
