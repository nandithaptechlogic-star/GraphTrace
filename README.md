# CogniVex — AI-Powered Enterprise Knowledge Graph Explorer

CogniVex parses COBOL source programs and copybooks into a live Neo4j knowledge graph and provides an interactive visual explorer with progressive abstraction, upstream/downstream change-impact analysis, and grounded natural-language Q&A without requiring Cypher expertise.

## Main Features
- **Multi-Source & COBOL/SQL Ingestion:** Uses ProLeap COBOL Parser (`v2.4.0`, ANTLR4) plus a structured SQL DDL parser (`BANKING_SCHEMA.sql`, `Table`, `Column`, `REFERENCES` FKs, `View`, `StoredProcedure`, `EXEC SQL` linking) across 5 input methods: Bundled Samples, Custom Files, Local Folder (`webkitdirectory`), ZIP Archive, and HTTPS GitHub URL.
- **Interactive Graph Explorer & Themes:** React + TypeScript + Cytoscape.js canvas with Dagre/COSE/Concentric layouts, persistent Light & Dark themes, paginated subgraphs (`offset`/`hasMore`), search, type filters, lazy neighborhood expansion, source evidence viewer, and live JSON/CSV/PNG/SVG graph export.
- **Progressive Abstraction:** Drill down across 6 levels (`Enterprise` → `System` → `Program` → `Section` → `Paragraph` → `Variable`).
- **Visual Impact Analysis:** Directional upstream and downstream traversal with direct (1-hop) vs. indirect (multi-hop) grouping, multiple paths, depth bounds, and safe cycle termination.
- **Grounded AI Exploration:** Provider-independent AI layer (local Ollama or hosted Gemini / OpenAI-compatible APIs) backed strictly by 10 approved, parameterized, read-only Cypher query templates.

## Technology Stack
- **Frontend:** React 18, TypeScript, Vite, Cytoscape.js
- **Backend:** Python 3.14, FastAPI, Pydantic v2, official `neo4j` driver
- **Graph Database:** Neo4j 5.26 LTS (Community locally; AuraDB Free for cloud)
- **COBOL Parser:** ProLeap COBOL Parser 2.4.0 (Java 21)
- **AI Runtime:** Ollama (`qwen2.5-coder:7b`) locally; Gemini / OpenAI-compatible APIs for hosted deployment

## Prerequisites
- Windows 11 with PowerShell
- Python 3.12+ (verified on 3.14.3)
- Node.js 20+ (verified on 22.22.3; use `npm.cmd` if PowerShell script execution is restricted)
- Java 21 JDK (Eclipse Temurin / OpenJDK 21)
- Neo4j 5.26 Community Edition (local) or Neo4j AuraDB connection
- Optional: Ollama (`qwen2.5-coder:7b`) or a Gemini/OpenAI API key

## Quick Setup & Run (Local Windows 11)
1. Copy `backend\.env.example` to `backend\.env` and set your `NEO4J_READ_PASSWORD` and `NEO4J_WRITE_PASSWORD`.
2. Install backend dependencies:
   ```powershell
   cd backend
   python -m pip install -r requirements.txt
   ```
3. Install frontend dependencies:
   ```powershell
   cd ..\frontend
   npm.cmd install
   ```
4. Build the COBOL parser JAR and launch the local stack (Neo4j + FastAPI + Vite):
   ```powershell
   cd ..
   .\start-local.ps1
   ```
5. Open `http://127.0.0.1:5173` and click **Ingest COBOL → Ingest Bundled Samples** (or upload `.cbl`/`.cob`/`.cpy` files).

## Public Deployment
Not yet deployed to a live public URL from this local environment because cloud hosting and Neo4j AuraDB account credentials are external to this machine. Container and platform manifests are ready in `infra/Dockerfile`, `infra/docker-compose.yml`, `infra/render.yaml`, and `frontend/vercel.json`.

## Detailed Guides
- [Manual Build-From-Scratch Guide](docs/BUILD_FROM_SCRATCH.md)
- [Project Architecture & Technical Explanation](docs/PROJECT_EXPLANATION.md)
