# Deployment Verification Report — CogniVex

## 1. Local Development & Runtime Stack (Verified Live)
- **Neo4j 5.26.0 Community:** Running via `.local-services\neo4j-community-5.26.0\bin\neo4j.bat` on `bolt://127.0.0.1:7687` (`cognivex_reader` `READ_ACCESS` + `neo4j` write user).
- **FastAPI Backend:** Running via `uvicorn app.main:app --host 127.0.0.1 --port 8000` (`Python 3.14.3`, `JAVA_HOME` JDK `21.0.11`, `node v22.22.3`, `ts_ast_exporter.mjs`, `sqlglot==30.40.0`, `tree-sitter-rust==0.24.2`, `PyJWT==2.15.1`).
- **Frontend:** Vite dev server on `http://127.0.0.1:5173/` and verified production build (`npx tsc -b && npm run build` -> `dist/`).
- **Launcher Scripts:** `start-local.ps1` and `stop-local.ps1` inspected and aligned with local `.local-services` paths.

## 2. Container & External Capabilities (Verified Status)
- **Docker (`infra/Dockerfile`, `infra/docker-compose.yml`, `.dockerignore`):** Verified on Docker `29.10.1` + Compose `v5.8.1` (WSL2 Linux engine):
  - `docker compose -f infra/docker-compose.yml config --quiet` exited `0`.
  - Multi-stage `docker build -f infra/Dockerfile -t cognivex:verify .` succeeded (`937MB` image, `1.15MB` build context via `.dockerignore`).
  - Container smoke test verified `/api/health`, `HTTP 200` serving `/app/frontend/dist/index.html` (`1531 B`), `ProLeap` JAR (`24.9 MB`), `OpenJDK 21.0.13.1`, `Node v20.19.2`, `Git 2.47.3`, and confirmed `.env` / `.cognivex_auth.db` are excluded from the image.
- **Rust Toolchain (`cargo`/`rustc`):** Not installed on host; Rust parsing uses `tree-sitter-rust` AST in Python rather than `cargo`/`syn`.
- **Hosted AI Providers (`GEMINI_API_KEY`):** Configured and **verified live** using `gemini:gemini-3.5-flash-lite` via `x-goog-api-key` header (`2.36s – 2.96s` end-to-end `/api/ai/query` with graph citations; `HOSTED_AI_API_KEY` remains unset/mock-tested).
- **Email OTP (`BREVO_API_KEY`) & Cloud Deploy (`vercel.json` / `render.yaml`):** `BREVO_API_KEY` / `BREVO_SENDER_EMAIL` are unset in local `.env` (real inbox OTP test pending); Vercel frontend + Render/AuraDB cloud deploy pending user push.
- **Private GitHub PAT Clone:** Credential-header passing (`GIT_CONFIG_*`), redaction, and timeout cleanup are verified via `test_stage4_5_ingestion.py`; live remote private GitHub repo clone with a real PAT is **`NOT VERIFIED`** without user PAT.
