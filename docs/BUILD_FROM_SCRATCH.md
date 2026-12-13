# CogniVex — Manual Build-From-Scratch Guide (Windows 11)

This guide explains how to rebuild **CogniVex** from an empty folder on Windows 11 using PowerShell, understand every module, verify each component, run it locally, and deploy it publicly.

---

## 1. Required Software & Prerequisites

Install the following tools on Windows 11 (64-bit):

1. **Python 3.12+** (tested on Python 3.14.3)
   - Verify in PowerShell: `python --version`
2. **Node.js 20+ LTS** (tested on Node v22.22.3)
   - Verify: `node --version`
   - Note: If PowerShell blocks `npm.ps1` due to execution policy, use `npm.cmd` instead of `npm`.
3. **Eclipse Temurin OpenJDK 21** (required for both Neo4j 5.26 LTS and ProLeap COBOL Parser)
   - Verify: `java -version`
4. **Apache Maven 3.9.9** (portable ZIP — no admin required)
5. **Neo4j Community Edition 5.26.0** (portable Windows ZIP — no Docker required)
6. **Optional Local AI:** [Ollama](https://ollama.com/) with `qwen2.5-coder:7b` (`ollama pull qwen2.5-coder:7b`)

---

## 2. Create the Project Folder Structure

Open PowerShell and create the workspace layout:

```powershell
mkdir C:\cognivex
cd C:\cognivex
mkdir backend\app\ai, backend\app\api, backend\app\db, backend\app\graph, backend\app\ingestion, backend\tests
mkdir parser\src\main\java\com\cognivex\parser, parser\src\main\resources
mkdir frontend\src\api, frontend\src\components, frontend\src\types
mkdir samples\edge_cases, docs, infra, .local-services
```

---

## 3. Install Neo4j 5.26 LTS & Apache Maven Locally

1. **Download and extract Neo4j 5.26.0 and Maven 3.9.9 into `.local-services\`:**
   ```powershell
   curl.exe -L -o .local-services\maven.zip https://archive.apache.org/dist/maven/maven-3/3.9.9/binaries/apache-maven-3.9.9-bin.zip
   Expand-Archive .local-services\maven.zip -DestinationPath .local-services -Force
   Remove-Item .local-services\maven.zip

   curl.exe -L -o .local-services\neo4j.zip https://dist.neo4j.org/neo4j-community-5.26.0-windows.zip
   Expand-Archive .local-services\neo4j.zip -DestinationPath .local-services -Force
   Remove-Item .local-services\neo4j.zip
   ```
2. **Set the initial Neo4j password BEFORE starting Neo4j for the first time:**
   ```powershell
   $env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-21.0.11.10-hotspot"
   .\.local-services\neo4j-community-5.26.0\bin\neo4j-admin.bat dbms set-initial-password "YOUR_LOCAL_NEO4J_PASSWORD"
   ```
3. **Start Neo4j in console mode** (keep this terminal open or let `start-local.ps1` launch it):
   ```powershell
   .\.local-services\neo4j-community-5.26.0\bin\neo4j.bat console
   ```
   Wait for `Bolt enabled on localhost:7687.`

---

## 4. Module 1 — COBOL Parser (`parser/`)

- **What it does:** Parses COBOL source files and `.cpy` copybooks into a JSON Abstract Semantic Graph (programs, files, variables, sections, paragraphs, `CALL`, `PERFORM`, `READ`/`WRITE`, `IF`/`EVALUATE` business rules, and unsupported `EXEC` blocks) with exact line numbers.
- **Why it is needed:** Regex or keyword matching misreads COBOL copybooks, nested levels, and control flow. ProLeap provides a real ANTLR4 COBOL-85 grammar and copybook preprocessor.
- **Selected vs. Alternatives:** Selected ProLeap COBOL Parser (`v2.4.0` via JitPack) over custom regex (fragile) and GnuCOBOL `cobc` (compiler, not an AST JSON exporter).
- **Files:**
  - `parser/pom.xml` — declares `com.github.uwol:proleap-cobol-parser:v2.4.0`, `jackson-databind:2.18.2`, and `maven-shade-plugin`.
  - `parser/src/main/resources/log4j2.xml` — routes ProLeap logs to `stderr` so `stdout` stays pure JSON.
  - `parser/src/main/java/com/cognivex/parser/CobolAstExporter.java` — CLI entrypoint (`--file`, `--copybook-dir`, `--format`).
- **Build & Test:**
  ```powershell
  cd C:\cognivex\parser
  ..\.local-services\apache-maven-3.9.9\bin\mvn.cmd package
  java -jar target\cognivex-cobol-parser.jar --file ..\samples\ACCTMGR.cbl --copybook-dir ..\samples
  ```
  **Expected result:** Clean JSON printed to stdout with `"status" : "ok"`, `"programId" : "ACCTMGR"`, `"calls"`, `"fileOps"`, and `"businessRules"`.

---

## 5. Module 2 — Backend API, Neo4j Client & Ingestion (`backend/`)

- **What it does:** Hosts REST APIs (`/api/health`, `/api/ingest/*`, `/api/graph/*`, `/api/impact/*`, `/api/ai/query`), enforces rate limiting and read/write session separation, and ingests ProLeap JSON into Neo4j.
- **Selected vs. Alternatives:** Selected Python FastAPI over Node.js Express for native Pydantic validation, official `neo4j` driver support, and concise async AI orchestration.
- **Install dependencies:**
  ```powershell
  cd C:\cognivex\backend
  python -m pip install -r requirements.txt
  ```
- **Configure environment (`backend\.env`):**
  Copy `backend\.env.example` to `backend\.env` and fill safe values:
  ```ini
  APP_ENV=local
  APP_PORT=8000
  CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
  NEO4J_URI=bolt://127.0.0.1:7687
  NEO4J_DATABASE=neo4j
  NEO4J_READ_USER=neo4j
  NEO4J_READ_PASSWORD=YOUR_LOCAL_NEO4J_PASSWORD
  NEO4J_WRITE_USER=neo4j
  NEO4J_WRITE_PASSWORD=YOUR_LOCAL_NEO4J_PASSWORD
  AI_PROVIDER=ollama
  OLLAMA_BASE_URL=http://127.0.0.1:11434
  OLLAMA_MODEL=qwen2.5-coder:7b
  ```
  *(In production on Neo4j Aura/Enterprise, set `NEO4J_READ_USER` to a dedicated read-only user.)*
- **Important files:**
  - `backend/app/db/neo4j_client.py` — separates `read_session()` (`neo4j.READ_ACCESS`) from `write_session()`.
  - `backend/app/db/schema.py` — creates uniqueness constraints and property indexes across all 13 node labels (including `Copybook`, `Table`, `Column`, `View`, `StoredProcedure`).
  - `backend/app/ingestion/parser_service.py` — validates extensions/sizes, detects `FIXED` vs `TANDEM`, extracts `COPY` includes, calls the Java JAR with multi-dir `--copybook-dir`.
  - `backend/app/ingestion/sql_parser.py` & `sql_ingestor.py` — parses SQL DDL schemas (`CREATE TABLE`, PK/FK, `INDEX`, `VIEW`, `PROCEDURE`) and COBOL `EXEC SQL` table references into Neo4j via batched `UNWIND`.
  - `backend/app/ingestion/project_ingestor.py` — unified pipeline for bundled samples, file/folder uploads, safe ZIP extraction (ZIP-slip/symlink/size guards), and shallow HTTPS GitHub cloning with secret masking.
  - `backend/app/ingestion/graph_ingestor.py` — runs transactional batched `UNWIND`/`MERGE` ingestion preserving provenance.
  - `backend/app/graph/queries.py` — approved, paginated, slimmed Cypher templates (`offset`/`limit`/`hasMore`, 20s TTL cache) for all 6 abstraction levels.
  - `backend/app/graph/impact.py` — BFS upstream/downstream impact traversal (`ONE_HOP_EDGE_LIMIT = 500`) with cycle detection.
  - `backend/app/ai/providers.py` & `pipeline.py` — Ollama/OpenAI/Gemini adapters + 9-step grounded query pipeline (10 approved read-only templates).
  - `backend/app/security.py` — per-IP rate limiting and HTTP security headers.
- **Run backend & tests:**
  ```powershell
  cd C:\cognivex\backend
  python -m pytest -v
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
  Verify health at `http://127.0.0.1:8000/api/health`.

---

## 6. Module 3 — Frontend Graph Explorer (`frontend/`)

- **What it does:** Renders the interactive Cytoscape.js knowledge graph, 6-level abstraction stepper, relationship/type filters, Light & Dark themes (`localStorage` persisted), provenance inspector, visual impact highlighter, 5-tab project ingestion modal (`Samples`, `Files / SQL`, `Local Folder`, `ZIP Archive`, `GitHub URL`), Graph Export (`JSON`, `CSV`, `PNG`, `SVG`), and AI insights panel.
- **Selected vs. Alternatives:** Selected React + TypeScript + Cytoscape.js over D3 (more boilerplate for interactive graph state/compound nodes) and Sigma.js (weaker declarative edge/label ergonomics for subgraphs).
- **Install & Run:**
  ```powershell
  cd C:\cognivex\frontend
  npm.cmd install
  npm.cmd run build
  npm.cmd run dev -- --host 127.0.0.1 --port 5173
  ```
  Open `http://127.0.0.1:5173`.

---

## 7. Independent Local Backup Startup

From the project root (`C:\cognivex`):
```powershell
.\start-local.ps1
```
To stop local services cleanly:
```powershell
.\stop-local.ps1
```
- **Required local services:** Neo4j 5.26 (`127.0.0.1:7687`), FastAPI backend (`127.0.0.1:8000`), Frontend (`127.0.0.1:5173`).
- **Optional local service:** Ollama (`127.0.0.1:11434`). If Ollama is stopped, CogniVex remains fully operational and automatically uses deterministic graph-grounded summaries for AI queries.

---

## 8. Public Cloud Deployment (Neo4j AuraDB + Render / Docker)

1. Create a **Neo4j AuraDB Free** instance (keep Bolt URI `neo4j+s://...` and credentials; create a read-only user if supported on your tier, otherwise use Bolt `READ_ACCESS` session enforcement).
2. Configure a hosted AI key (`GEMINI_API_KEY` with `AI_PROVIDER=gemini`, or `HOSTED_AI_API_KEY` with `AI_PROVIDER=openai_compatible`). Never point a public deployment at `127.0.0.1:11434`.
3. Deploy using `infra/render.yaml` (or any Docker host building `infra/Dockerfile`):
   - Set `APP_ENV=production`, `NEO4J_URI`, `NEO4J_READ_USER`, `NEO4J_READ_PASSWORD`, `NEO4J_WRITE_USER`, `NEO4J_WRITE_PASSWORD`, `AI_PROVIDER`, `GEMINI_API_KEY`, and `INGEST_API_KEY`.
4. After deployment, ingest COBOL samples once via the UI (**Ingest COBOL** modal using your `X-Ingest-Key`) or `POST /api/ingest/samples`.

---

## 9. Common Windows 11 Errors & Fixes

- **`npm.ps1 cannot be loaded because running scripts is disabled`**: Always invoke `npm.cmd` instead of `npm` in PowerShell.
- **`COBOL parser JAR missing`**: Run `..\.local-services\apache-maven-3.9.9\bin\mvn.cmd package` inside `parser\`.
- **`Neo4j failed to start / password rejected`**: Ensure `JAVA_HOME` points to JDK 21 and run `neo4j-admin.bat dbms set-initial-password` before the very first Neo4j startup.
- **`AI provider unavailable` on local backup**: Start Ollama (`ollama serve`) and ensure `qwen2.5-coder:7b` is pulled (`ollama pull qwen2.5-coder:7b`), or set `AI_PROVIDER=none`.
