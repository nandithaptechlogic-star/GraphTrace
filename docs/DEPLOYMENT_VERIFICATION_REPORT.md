# Deployment Verification Report — CogniVex

## 1. Local Development & Runtime Stack (Verified Live)
- **Neo4j 5.26.0 Community:** Running via `.local-services\neo4j-community-5.26.0\bin\neo4j.bat` on `bolt://127.0.0.1:7687` (`cognivex_reader` `READ_ACCESS` + `neo4j` write user).
- **FastAPI Backend:** Running via `uvicorn app.main:app --host 127.0.0.1 --port 8000` (`Python 3.14.3`, `JAVA_HOME` JDK `21.0.11`, `node v22.22.3`, `ts_ast_exporter.mjs`, `sqlglot==30.40.0`, `tree-sitter-rust==0.24.2`, `PyJWT==2.15.1`).
- **Frontend:** Vite dev server on `http://127.0.0.1:5173/` and verified production build (`npx tsc -b && npm run build` -> `dist/`).
- **Launcher Scripts:** `start-local.ps1` and `stop-local.ps1` inspected and aligned with local `.local-services` paths.

## 2. Container & External Capabilities (Honest Disclosures)
- **Docker (`infra/Dockerfile`, `infra/docker-compose.yml`):** Updated `Dockerfile` runtime stage (`openjdk-21-jre-headless`, `git`, `nodejs`, `typescript`) and `docker-compose.yml` (`NEO4J_READ_USER=cognivex_reader`, `AUTH_JWT_SECRET`). **Container build/runtime execution is `NOT VERIFIED / BLOCKED`** because `docker` CLI is not installed on this Windows host.
- **Rust Toolchain (`cargo`/`rustc`):** Not installed on host; Rust parsing uses `tree-sitter-rust` AST in Python rather than `cargo`/`syn`.
- **Hosted AI Providers (`GEMINI_API_KEY`, `HOSTED_AI_API_KEY`):** Both are unset (`False`) on host; `GeminiProvider` and `OpenAICompatibleProvider` HTTP handling & JSON/text parsing are verified via mocked `httpx` tests (`test_part_f_ai_providers.py`), while **live hosted API calls remain `NOT VERIFIED`**.
- **Private GitHub PAT Clone:** Credential-header passing (`GIT_CONFIG_*`), redaction, and timeout cleanup are verified via `test_stage4_5_ingestion.py`; live remote private GitHub repo clone with a real PAT is **`NOT VERIFIED`** without user PAT.
