# CogniVex — Project Input & Ingestion Capability Audit

**Audit Scope:** Inspected `backend/app/api/ingest.py`, `backend/app/ingestion/parser_service.py`, `backend/app/ingestion/graph_ingestor.py`, `parser/src/main/java/com/cognivex/parser/CobolAstExporter.java`, and the live `IngestModal` UI at `http://127.0.0.1:5173/`.

---

## Summary Matrix

| Input Channel | Status | What Actually Exists | Critical Gaps / Risks |
|---|---|---|---|
| **Bundled COBOL Samples (`POST /api/ingest/samples`)** | **PASS** | Parses 5 `.cbl` files + 2 `.cpy` copybooks in `samples/` via ProLeap 2.4.0 and merges idempotently into Neo4j | None for standard COBOL-85 samples |
| **Individual COBOL File Upload (`POST /api/ingest/files`)** | **PARTIAL** | Multi-file upload (`accept=".cbl,.cob,.cpy"`), rejects empty files, extensions outside `{.cbl,.cob,.cpy}`, and files > `1,048,576` bytes | Uploads are written flat into a temporary directory (`Path(upload.filename).name`), which discards subdirectory paths and fails if duplicate filenames exist across folders; no progress bar |
| **A. GitHub Repository URL** | **NOT IMPLEMENTED** | Absent from both UI (`IngestModal.tsx`) and backend (`ingest.py`) | Cannot clone/fetch public or private repos, select branches/commits, exclude `node_modules`/build artifacts, or resolve nested copybook directories |
| **B. Local Project Folder** | **NOT IMPLEMENTED** | Absent from UI (`<input>` lacks `webkitdirectory`) and no backend folder-scanner API for user paths | Users cannot select an entire local directory tree; `ingest_directory` only iterates top-level `directory.iterdir()` non-recursively |
| **C. Project ZIP Upload** | **NOT IMPLEMENTED** | `.zip` is rejected (`Unsupported file extension '.zip'`); no `zipfile` extraction or ZIP-slip validation exists | Cannot unpack nested project archives or enforce archive entry count / uncompressed size limits |
| **D. Enterprise Database Schema / DDL** | **NOT IMPLEMENTED** | No SQL DDL parser, schema export reader, stored-procedure analyzer, FK extractor, or DB metadata connector exists | Only `FD`/`SELECT ASSIGN TO` physical files inside COBOL source and `:Table` read compatibility in queries exist; standalone database schemas cannot be ingested |
| **E. Running Application Analysis** | **NOT IMPLEMENTED** | No OpenAPI/Swagger ingestor, log parser, distributed trace ingestor, or runtime dependency observer exists | Purely static COBOL-85 source analysis |

---

## Detailed Findings by Channel

### A. GitHub Repository URL — `NOT IMPLEMENTED`
- **Inspected:** `frontend/src/components/IngestModal.tsx` and `backend/app/api/ingest.py`.
- **Gap:** No endpoint accepts a GitHub URL, PAT/OAuth token, or branch/ref. Neither `git clone --depth 1` nor GitHub archive/API tree discovery is implemented.
- **Required for Production:** Validated HTTPS GitHub cloning/tarball download with SSRF/URL allowlisting, private-token header handling (never persisted/logged), `.gitignore`/artifact directory exclusions, recursive multi-language & COBOL/copybook discovery, and commit SHA provenance.

### B. Local Project Folder — `NOT IMPLEMENTED`
- **Inspected:** `IngestModal.tsx` line 63 (`<input type="file" multiple accept=".cbl,.cob,.cpy" />`).
- **Gap:** Browser folder selection (`webkitdirectory`) is not enabled, and `backend/app/ingestion/graph_ingestor.py:ingest_directory` is non-recursive (`directory.iterdir()`), only scans top-level files in `samples/`, and is not exposed for arbitrary paths (which also requires path-sandbox protections).

### C. ZIP Upload — `NOT IMPLEMENTED`
- **Inspected:** `ALLOWED_COBOL_EXTENSIONS = {".cbl", ".cob", ".cpy"}` in `parser_service.py` line 14.
- **Test Observed:** Uploading any non-`.cbl/.cob/.cpy` extension returns `"Unsupported file extension ..."` (verified by `test_upload_rejects_malformed_and_invalid_extension`).
- **Required for Safe ZIP Support:** Unpack via `zipfile.ZipFile` with strict ZIP-slip canonical-path verification (`target.resolve().is_relative_to(root)`), uncompressed-size bomb limit (`max_total_bytes` + `max_file_count`), duplicate-filename preservation via relative path IDs, nested copybook directory resolution, and per-file unsupported-extension skipping without aborting valid files.

### D. Enterprise Database Structure (SQL DDL / Schemas) — `NOT IMPLEMENTED`
- **Distinction:** Static schema analysis (tables, columns, primary/foreign keys, views, stored procedures) is distinct from reading production row data. Neither is implemented.
- **Current Limitation:** `CobolAstExporter.java` only extracts COBOL `FILE-CONTROL` / `FD` datasets (`File` nodes). Embedded `EXEC SQL ... END-EXEC` blocks (verified via `samples/edge_cases/SQLDIALECT.cbl`) are logged as `unsupportedConstructs` rather than parsed into table/column nodes.

### E. Running Applications (APIs, Logs, Traces) — `NOT IMPLEMENTED`
- CogniVex has no runtime telemetry, OpenAPI spec parser, log parser, or trace collector. Any runtime-observation capability added later must clearly separate observed runtime call edges from static source edges.
