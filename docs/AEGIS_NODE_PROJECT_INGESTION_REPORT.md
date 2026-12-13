# CogniVex — Real-World Local Project Ingestion Report (`Aegis-Node`)

**Isolated Project Namespace:** `AEGIS-NODE`  
**Ingestion Workflow Tested:** `POST /api/ingest/zip`  

---

## 1. Honest Desktop File Inspection & Archive Safeguard Verification

- **Desktop Search Result:** Both `C:\Users\Nanditha P\Desktop` and `C:\Users\Nanditha P\OneDrive\Desktop` were searched thoroughly before ingestion (`Get-ChildItem -Force`). **`aegis_node.zip` does NOT exist on either Desktop.**
- **What Exists on Disk (Preserved Untouched):**
  1. `C:\Users\Nanditha P\OneDrive\Desktop\aegis_node\` (unzipped project directory containing `aegis_agent/`, `aegis_server/`, `deploy/`, `tests/`, `tools/`, `README.md`, and local runtime `.db` / `.venv`).
  2. `C:\Users\Nanditha P\Projects\aegisnode\aegisnode.zip` (`14,760` entries, mostly bundled Python virtual environment `.pyc`/`.pyd`/`.lib`, `> 25 MB`).
- **Tests Executed Without Modifying Originals:**
  1. **Oversized Archive Guard (`C:\Users\Nanditha P\Projects\aegisnode\aegisnode.zip`):** Uploaded directly to `POST /api/ingest/zip` -> rejected cleanly with **`HTTP 400`** (`"ZIP archive exceeds 25 MB limit."`).
  2. **Clean Source Archive Staged in Scratch (`aegis_node_from_desktop.zip`):** Packaged untouched source files from `C:\Users\Nanditha P\OneDrive\Desktop\aegis_node` (`62` source/config files, `148,660` bytes, excluding `venv`/`Lib`/`site-packages`/runtime `.db`/`.log`/`.joblib`) and ingested via `POST /api/ingest/zip` (`system_name="AEGIS-NODE"`).

---

## 2. File Discovery, Parsing & Unsupported Artifacts

- **Files Discovered in Archive:** **`62`**
- **Supported Files Parsed (`34 succeeded, 0 failed`):**
  - **PostgreSQL DDL (`aegis_server/schema.sql`):** `5` SQL Tables + `49` Columns + `4` declared Foreign Key `REFERENCES` edges (`users`, `refresh_tokens`, `nodes`, `telemetry`, `incidents` extracted; `HYPERTABLE` / TimescaleDB comments ignored safely).
  - **Python AST Modules (`32` `.py` files across `aegis_agent/`, `aegis_server/`, `tests/`, `tools/`):** Classes (`29`), Functions & Methods (`211`), FastAPI `Endpoint` routes (`32`), module constants (`98`), verified internal `IMPORTS` (`21`), AST `CALLS` (`174` combined with HTTP client calls).
  - **Frontend HTML+JS (`aegis_server/static/index.html`):** Inline `<script>` scan extracted verified `fetch()` API client calls matching exact backend routes!
- **Skipped Unsupported Config / Infra Files (`28` files — `NOT SUPPORTED`, counted honestly):** `.bat` (`9`), `.sh` (`5`), `.md` (`4`), `.service` (`2`), `.json` (`2`), `.txt` (`2`), `.example` (`1`), `.yml` (`1`), `[no-ext]` `Dockerfile` (`1`), `.conf` `nginx.conf` (`1`).

---

## 3. Knowledge Graph Structure & Verified Evidence (`AEGIS-NODE`)

- **Isolated Neo4j Counts (`GET /api/graph/stats?project=AEGIS-NODE`):**
  - **Total Nodes:** **`458`** (`Function: 211`, `Variable: 98`, `Column: 49`, `Module: 33`, `Endpoint: 32`, `Class: 29`, `Table: 5`, `System: 1`)
  - **Total Edges:** **`656`** (`DEFINES: 338`, `CALLS: 174`, `HAS_COLUMN: 49`, `CONTAINS: 38`, `EXPOSES: 32`, `IMPORTS: 21`, `REFERENCES: 4`)
  - **Idempotency:** Repeat ZIP upload (`2.09s` -> `1.88s`) produced exact identical **`458` / `656`** counts.
- **Verified Cross-Layer Relationships:**
  - **Backend FastAPI Routes (`EXPOSES`):** e.g., `login -> POST /api/v1/auth/login` (`aegis_node/aegis_server/app/main.py:248`), `refresh -> POST /api/v1/auth/refresh` (`:271`), `logout -> POST /api/v1/auth/logout` (`:300`), `ws_ticket` (`:309`), `switch_account` (`:315`), `create_user` / `list_users` / `delete_user` (`:324–347`).
  - **Frontend JS -> Backend API (`CALLS` matched strictly on URL path):**
    - `aegis_node/aegis_server/static/index.html` line `1181` -> `POST /api/v1/auth/login`
    - `aegis_node/aegis_server/static/index.html` line `594` -> `POST /api/v1/auth/refresh`
    - `aegis_node/aegis_server/static/index.html` line `1191` -> `POST /api/v1/auth/logout`
  - **Database Schema (`REFERENCES`):** `refresh_tokens -> users`, `nodes -> users`, `telemetry -> nodes`, `incidents -> nodes`.
- **Honest Structural Limitation Found (`TESTS` Edges & Schema Abstraction):**
  - **`test_*.py` modules had `0` top-level `TESTS` edges** because Aegis-Node's tests (`test_api_and_security.py`, `test_pipeline_and_ml.py`, etc.) use lazy inside-function imports (`def test_...(): from app.main import ...`) or pytest fixtures in `conftest.py` rather than module top-level `import` statements; CogniVex did NOT fabricate `TESTS` links by name similarity.
  - Docker/Nginx/systemd configs (`Dockerfile`, `docker-compose.yml`, `nginx.conf`, `.service`) remain unsupported (`skippedUnsupportedCount`).
