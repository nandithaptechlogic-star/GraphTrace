# CogniVex — Complete Build-From-Scratch Guide (Windows 11)

This step-by-step guide explains how to reproduce **CogniVex** from an empty workspace on Windows 11 using PowerShell, understand every layer of the system, verify the build with automated tests, and launch or deploy the application. *(Also see [BUILD_FROM_SCRATCH.md](BUILD_FROM_SCRATCH.md) referenced by `start-local.ps1`.)*

---

## 1. Prerequisites & Exact Versions Verified

1. **Python 3.12+** (verified on `Python 3.14.3`) -> `python --version`
2. **Node.js 20+ LTS** (verified on `Node v22.22.3`) -> `node --version` (always use `npm.cmd` in PowerShell if execution policy blocks `npm.ps1`)
3. **Eclipse Temurin OpenJDK 21** (verified on `OpenJDK 21.0.11.10`) -> `java -version`
4. **Apache Maven 3.9.9** (portable ZIP inside `.local-services\apache-maven-3.9.9`)
5. **Neo4j Community Edition 5.26.0** (portable ZIP inside `.local-services\neo4j-community-5.26.0`)
6. **Git for Windows 2.31+** (verified on `git version 2.54.0.windows.1` for `GIT_CONFIG_COUNT` in-memory HTTP extraheader auth)
7. **Optional Local AI:** Ollama (`http://127.0.0.1:11434`) with `qwen2.5-coder:7b` (`ollama pull qwen2.5-coder:7b`)

---

## 2. Create Workspace Layout

```powershell
mkdir C:\cognivex
cd C:\cognivex
mkdir parser\src\main\java\com\cognivex\parser, parser\src\main\resources
mkdir backend\app\ai, backend\app\api, backend\app\db, backend\app\graph, backend\app\ingestion, backend\tests
mkdir frontend\src\api, frontend\src\components, frontend\src\types, frontend\src\utils, frontend\src\__tests__
mkdir samples\edge_cases, docs, infra, .local-services
```

---

## 3. Install Portable Neo4j 5.26.0 & Maven 3.9.9

```powershell
curl.exe -L -o .local-services\maven.zip https://archive.apache.org/dist/maven/maven-3/3.9.9/binaries/apache-maven-3.9.9-bin.zip
Expand-Archive .local-services\maven.zip -DestinationPath .local-services -Force
Remove-Item .local-services\maven.zip

curl.exe -L -o .local-services\neo4j.zip https://dist.neo4j.org/neo4j-community-5.26.0-windows.zip
Expand-Archive .local-services\neo4j.zip -DestinationPath .local-services -Force
Remove-Item .local-services\neo4j.zip

$env:JAVA_HOME = "C:\Program Files\Eclipse Adoptium\jdk-21.0.11.10-hotspot"
.\.local-services\neo4j-community-5.26.0\bin\neo4j-admin.bat dbms set-initial-password "YOUR_LOCAL_NEO4J_PASSWORD"
```

Start Neo4j (`Bolt enabled on localhost:7687`):
```powershell
.\.local-services\neo4j-community-5.26.0\bin\neo4j.bat console
```

---

## 4. Build Module 1 — ProLeap COBOL Parser (`parser/`)

- **Role:** Wraps `com.github.uwol:proleap-cobol-parser:v2.4.0` (ANTLR4 COBOL-85) + `jackson-databind:2.18.2` inside an executable shaded JAR (`target/cognivex-cobol-parser.jar`).
- **Key Semantic Features (`CobolAstExporter.java`):**
  - Preserves section (`COBOL_SECTION`) and paragraph (`COBOL_PARAGRAPH`) boundaries, `CALL` vs dynamic `CALL`, `PERFORM THRU` ranges, file I/O (`READ`/`WRITE`/`REWRITE`), nested `COPY` includes, `IF`/`EVALUATE` rule conditions with original whitespace preserved, and safe diagnostic reporting of `EXEC SQL`, `EXEC CICS`, and `EXEC SQLIMS` in `unsupportedConstructs`.
  - Routes `log4j2.xml` output strictly to `stderr` so `stdout` remains valid JSON.
- **Build & Verify:**
  ```powershell
  cd parser
  ..\.local-services\apache-maven-3.9.9\bin\mvn.cmd -q package
  java -jar target\cognivex-cobol-parser.jar --file ..\samples\ACCTMGR.cbl --copybook-dir ..\samples
  ```

---

## 5. Build Module 2 — FastAPI Backend (`backend/`)

- **Install dependencies:**
  ```powershell
  cd ..\backend
  python -m pip install -r requirements.txt
  ```
- **Create `backend\.env` from `backend\.env.example`:**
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
  AI_TIMEOUT_SEC=60
  ```
- **Architecture Summary:**
  - `app/db/neo4j_client.py` & `schema.py`: Separates `READ_ACCESS` vs `WRITE_ACCESS` sessions; creates `14` constraints & `24` indexes.
  - `app/ingestion/parser_service.py`, `sql_parser.py`, `sql_ingestor.py`, `graph_ingestor.py`, `project_ingestor.py`: Transactional batched `UNWIND/MERGE` ingestion for COBOL, SQL DDL, ZIPs (streamed byte/count/ZIP-slip/symlink guards), folder uploads, and HTTPS GitHub repos using zero-disk `GIT_CONFIG_COUNT` header injection.
  - `app/graph/queries.py` & `impact.py`: Paginated 6-level abstraction queries, cross-page cluster queries, and cycle-safe bounded BFS (`ONE_HOP_EDGE_LIMIT = 500`).
  - `app/ai/pipeline.py` & `providers.py`: 9-step controlled query pipeline over `11` allowlisted read-only Cypher templates with citation extraction, ambiguity/unsupported guards, and `deterministic-fallback`.
- **Run Backend Regression Suite:**
  ```powershell
  python -m pytest tests -v
  ```
  Expected: **`30 passed`**.

---

## 6. Build Module 3 — React + Cytoscape Frontend (`frontend/`)

- **Install, Test & Build:**
  ```powershell
  cd ..\frontend
  npm.cmd install
  npm.cmd test
  npm.cmd run build
  ```
  Expected Vitest: **`Test Files 2 passed (2), Tests 10 passed (10)`**.  
  Expected Vite build: `0` TypeScript errors in `dist/`.
- **Key UI Features (`src/App.tsx`, `src/components/GraphCanvas.tsx`, `src/components/RightInspector.tsx`, `src/index.css`):**
  - 6-level Progressive Abstraction + server cluster bar + `Cluster Map`.
  - Continuous unrestricted zoom (`2%`–`1600%`, `[data-testid="zoom-percent"]`), zoom preserved on node click, `touch-action: none; overscroll-behavior: contain;` scroll isolation.
  - Interactive node & edge tap inspection (`[data-testid="selected-edge-bar"]`), lazy neighbor expand & snapshot `Collapse` (`[data-testid="collapse-expanded-btn"]`).
  - Persistent Light/Dark themes and `JSON`/`CSV`/`PNG`/`SVG` exports.

---

## 7. Run & Verify Full Local Stack on Windows 11

Always launch and stop safely (works even under Windows Restricted PowerShell policy):
```powershell
cd C:\cognivex
powershell -ExecutionPolicy Bypass -File .\start-local.ps1
```
Open `http://127.0.0.1:5173`, ingest samples via **`Ingest Bundled COBOL Samples`** (`217` nodes / `452` edges), verify `/api/health`, and stop cleanly afterward:
```powershell
powershell -ExecutionPolicy Bypass -File .\stop-local.ps1
```

---

## 8. Container & Public Cloud Notes (`infra/`)

- `infra/Dockerfile`, `infra/docker-compose.yml`, and `infra/render.yaml` package the Java parser JAR, Python FastAPI backend, and built `frontend/dist` bundle.
- For remote deployment on Render / Docker + Neo4j AuraDB Free, configure external `NEO4J_URI` (`neo4j+s://...`), read/write Neo4j credentials, `INGEST_API_KEY`, and a hosted AI key (`GEMINI_API_KEY` or `HOSTED_AI_API_KEY`).
