# Security and RBAC Audit — CogniVex

## 1. Authentication & Authorization (`backend/app/auth/service.py`)
- **Password Storage:** PBKDF2-HMAC-SHA256 (`240,000` iterations, 16-byte random salt per user) in SQLite (`backend/.cognivex_auth.db`, gitignored).
- **Session Tokens:** HS256 JWT (`PyJWT==2.15.1`, `cognivex` issuer, TTL `28800s`), SQLite `revoked_tokens` table checked on every request, active/disabled user re-checked per request.
- **Role Enforcement Matrix:**
  - `viewer`: `graph:read`, `ai:query`, `impact:read` (`403` on `/api/ingest/*`, `/api/admin/*`, `/api/graph/connection`).
  - `operator`: inherits `viewer` + `ingest:write`, `project:delete`, project-scoped via `enforce_project_permission()` (`403` on out-of-scope project or `/api/admin/*`).
  - `admin`: full user/role CRUD, connection diagnostics, legacy COBOL migration; protected against self-delete/self-disable and demoting/disabling the last active admin (`400`).

## 2. Least-Privilege Neo4j Reader (`backend/app/db/neo4j_client.py`)
- **Live Configuration:** Neo4j `5.26.0` **Community** edition (`WRITE_USER=neo4j`, `READ_USER=cognivex_reader`, `READ_ACCESS` Bolt session mode).
- **Community Edition Disclosure:** Neo4j 5.26.0 Community returns `UnsupportedAdministrationCommand` on `SHOW ROLES`/`GRANT ROLE`. Read-only safety is enforced via dedicated `cognivex_reader` user + Bolt `neo4j.READ_ACCESS` + `validate_read_only_cypher()` AST clause guard.
- **Verified Rejection:** `test_dedicated_neo4j_reader_rejects_database_writes` verified both `run_read()` and direct `_read_driver.session(default_access_mode=neo4j.READ_ACCESS)` reject `CREATE` queries.

## 3. Ingestion, API & Transport Protections
- **ZIP Extraction (`project_ingestor.py`):** Enforces `25 MB` archive limit, `50 MB` streamed uncompressed limit, `5 MB` per-file streamed limit, `1,000` sync / `5,000` async file limit, symlink rejection (`0o120000`), and ZIP-slip path traversal rejection.
- **GitHub PAT Safety:** Passed exclusively via `GIT_CONFIG_*` in-memory environment (`http.https://github.com/.extraheader`), never in `git clone` argv, and scrubbed by `_sanitize_token_text()`.
- **HTTP Guardrails (`security.py`):** Per-IP sliding-window `60 req/min` rate limiter + `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`.
