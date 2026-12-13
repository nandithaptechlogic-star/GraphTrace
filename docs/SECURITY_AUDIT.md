# CogniVex — Security & Ingestion Controls Audit

**Audit Date:** 2026-12-13  
**Inspected Files:** `backend/app/security.py`, `backend/app/config.py`, `backend/app/db/neo4j_client.py`, `backend/app/api/ingest.py`, `backend/app/ingestion/project_ingestor.py`, `backend/app/ingestion/parser_service.py`, `backend/app/ai/pipeline.py`, `frontend/src/components/GraphCanvas.tsx`, `frontend/src/api/client.ts`.

---

## 1. Security Control Verification Matrix

| Control / Attack Vector | Implementation Inspection | Live Probe / Test Verification | Verdict |
|---|---|---|---|
| **SQL/Cypher Injection via NL AI** | `pipeline.py` uses `APPROVED_TEMPLATES` + parameterized `$tok`, `$ids`, `$progs`; `UNSUPPORTED_PATTERNS` blocks mutation keywords | `test_day4_ai_pipeline.py` + `"DROP all Program nodes in Neo4j"` -> `status=unsupported`, `approvedTemplate=NONE` | **PASS** |
| **Read vs. Write DB Separation** | `Neo4jManager.read_session()` opens Bolt sessions with `default_access_mode=neo4j.READ_ACCESS` | `test_day6_security_and_integration.py::test_read_session_rejects_write_cypher` | **PASS** *(Note 1)* |
| **SSRF via GitHub Ingestion URL** | `GITHUB_URL_RE` (`^https://github\.com/([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+?)(?:\.git)?/?$`) | `test_stage4_5_ingestion.py` + Browser `file:///bad` -> `400`; `https://example.com/org/repo` -> `400` | **PASS** |
| **Command Injection (`git clone` / Java CLI)** | `subprocess.run(list_args, shell=False, ...)` in both `project_ingestor.py` and `parser_service.py`; strict branch regex | Code inspection (`project_ingestor.py:255-264`, `parser_service.py:75-97`) | **PASS** *(Note 2)* |
| **ZIP-Slip Path Traversal & Symlinks** | Rejects `norm_name.startswith("/")`, `".."`, drive prefixes, `!dest.is_relative_to(extract_root)`, and symlink mode `0o120000` | `test_stage4_5_ingestion.py` (`../../evil.cbl` -> `400`); Audit 6 probe (`bad_link.cbl` `0o120777` -> `400`) | **PASS** |
| **ZIP Archive Bomb / Memory Limits** | Checks `len(zip_bytes) <= 25 MB` & `len(infos) <= 1000`, sums header `info.file_size <= 50 MB`, then calls `src.read()` | Code inspection (`api/ingest.py:164`, `project_ingestor.py:195, 212`) | **PARTIAL (MEDIUM Finding)** |
| **GitHub PAT Redaction** | `_sanitize_token_text()` strips `token` from error strings; `IngestModal` uses `type="password"` and clears state | `test_stage4_5_ingestion.py` (`ghp_TESTSECRETTOKEN1234567890` absent from `400` error); however token is placed in `clone_url` CLI arg | **PARTIAL (MEDIUM Finding)** |
| **Nested Folders & Duplicate Filenames** | Preserves `relativePath` across subdirectories (`sub_a/PROG1.cbl`, `sub_b/PROG1.cbl`); `IGNORED_DIRS` excludes `node_modules`, `.git`, `target`, etc. | Audit 6 probe (`200`, both processed with full `relativePath`); `test_stage4_5_ingestion.py` | **PASS** |
| **Unsupported Extensions & Malformed Files** | Direct upload rejects disallowed extensions (`400`/per-file error); project ZIP/folder skips unsupported files safely (`skippedUnsupportedCount`) | `test_day2_ingestion.py`, Audit 6 (`empty.sql` -> `skipped`, `MALFORMED.cbl` -> syntax diagnostic) | **PASS** |
| **Temporary Directory Cleanup** | Uses Python `tempfile.TemporaryDirectory` context managers across upload, ZIP, and GitHub clone | Audit 6 `before_tmp` vs `after_tmp` count on `cognivex_*`: **`0` leaked directories** | **PASS** |
| **Rate Limiting & Security Headers** | `RateLimitAndSecurityMiddleware` enforces `requests_per_minute` (`429`) and sets `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy` | `test_day6_security_and_integration.py` | **PASS** |
| **Live Public GitHub Auth Clone** | Implemented in `ingest_github_repo` | Outbound remote cloning with valid public/private GitHub repo not executed live in this offline-bounded test run | **NOT VERIFIED** |

---

## 2. Vulnerabilities & Hardening Gaps Ranked by Severity

### Medium Severity
1. **Unbounded Streaming Risk in ZIP Decompression & Upload Buffering**
   - **Affected Files:** `backend/app/api/ingest.py` (line 164), `backend/app/ingestion/project_ingestor.py` (lines 195, 211–212).
   - **Detail:** `ingest_project_zip` reads the entire upload (`raw = await file.read()`) into memory before checking `MAX_ARCHIVE_BYTES`, and `ingest_zip_archive` checks `info.file_size` from the untrusted ZIP central directory header before executing `out.write(src.read())` without chunked byte counting. A maliciously crafted ZIP with a spoofed `file_size` header could decompress past `50 MB` into RAM/disk before failing.
2. **GitHub Personal Access Token Exposed in OS Subprocess Arguments**
   - **Affected File:** `backend/app/ingestion/project_ingestor.py` (lines 247–264).
   - **Detail:** When `access_token` is supplied, `clone_url` embeds `https://x-access-token:<token>@github.com/...` directly in the `git clone` command-line argument list. Although `_sanitize_token_text()` scrubs errors, local OS process inspection (`ps` / WMI / Process Explorer) can read the token briefly while `git.exe` runs instead of injecting credentials via `GIT_ASKPASS` or `http.extraHeader` env vars.

### Low / Informational Severity
3. **Optional Ingestion Auth & Shared Local DB Credentials (`Note 1`):** `INGEST_API_KEY` defaults to empty in `.env.example` (allowing unauthenticated `POST /api/ingest/*` if forgotten in production), and local setups where `NEO4J_READ_USER == NEO4J_WRITE_USER` rely on driver `READ_ACCESS` mode rather than a separate Neo4j Enterprise RBAC read-only user.
4. **Branch Regex Allows Leading Hyphen (`Note 2`):** `project_ingestor.py:243` allows `[A-Za-z0-9._/\-]{1,120}`; `--branch` precedes the argument in `cmd` (`git` treats it as the option value), so option injection did not succeed, but disallowing leading `-` is safer defense-in-depth.
5. **CSV Formula Prefix Unescaped:** `GraphCanvas.tsx:426` (`csvCell`) properly quotes commas/newlines/quotes (`RFC 4180`) but does not neutralize leading `=`, `+`, `-`, `@` characters against Excel spreadsheet formula injection if untrusted repository strings are exported.

---

## Post-Remediation Re-Verification

All security findings reported in Audit 6 have been remediated and verified with adversarial unit/integration tests (`test_stage4_5_ingestion.py` + `test_day6_security_and_integration.py`):

| Original Security Finding | Remediation Implemented | Verification & Observed Evidence | Post-Fix Status |
|---|---|---|---|
| **PAT Embedded in `git clone` CLI Args** (`project_ingestor.py`) | Replaced PAT-in-URL CLI embedding with temporary `git-credentials` store (`0o600`), `-c credential.helper= -c credential.helper=store --file=... -c credential.interactive=never`, explicit `0`-overwrite cleanup on success/failure/timeout/cancellation, URL-encoded PAT scrubbing, and `-` leading branch rejection. *(Note: on Windows 11 NTFS, `os.chmod(..., 0o600)` toggles only the read-only attribute while private access relies on user-scoped `%TEMP%` directory ACLs plus immediate overwrite/unlink in `finally:`.)* | `test_security_github_credential_store_and_timeout_cleanup`: confirms CLI `cmd` args contain clean HTTPS URL with zero token substrings, temp credential file removed after failure & `subprocess.TimeoutExpired`, and leaked secret scrubbed from returned error string. | **PASS** *(Private live GitHub remote against external credentials remains **NOT VERIFIED** without live token/remote)* |
| **Untrusted ZIP Metadata Pre-Check** (`project_ingestor.py`) | Implemented actual streamed decompression byte enforcement (`STREAM_CHUNK_BYTES = 65536`) tracking per-file byte count (`MAX_SINGLE_EXTRACTED_FILE_BYTES = 5 MB`) and cumulative extracted bytes (`MAX_UNCOMPRESSED_BYTES = 50 MB`) regardless of forged headers; streamed `/api/ingest/zip` upload size enforcement (`MAX_ARCHIVE_BYTES = 25 MB`). | `test_security_malicious_zips_and_cleanup`: tests spoofed header zip-bomb (`compress_size` / forged `file_size`), traversal (`../../evil.cbl`), symlink entry rejection, corrupt ZIP, and verifies staging cleanup after abort. | **PASS** |
| **CSV Formula Injection Risk** (`GraphCanvas.tsx`) | Updated `csvCell` to prefix leading `=`, `+`, `-` (non-numeric), `@`, `\t`, `\r` with `'` before RFC-4180 CSV quoting. | Verified via code review and frontend `tsc -b && vite build` + Vitest (`App.test.tsx`). | **PASS** |
