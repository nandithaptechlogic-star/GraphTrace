# CogniVex — Security & Reliability Audit

**Security Controls Covered:** Database read/write isolation, Cypher injection resistance, Windows Git credential handling, archive extraction limits, SSRF filtering, CSV formula sanitization, HTTP security headers, rate limiting, and failure-mode resilience.

---

## 1. Day 6 Security Remediation — Zero-Disk Git Credential Handling (Windows NTFS)

- **Audit Finding Identified on Day 1:** Previous git credential helper wrote a temporary file (`cognivex_cred_*`) and called POSIX `os.chmod(path, 0o600)`. On Windows 11 NTFS, `os.chmod` only flips the read-only attribute and does **not** strip inherited ACLs.
- **Fix Implemented (`backend/app/ingestion/project_ingestor.py`):**
  - Replaced file-backed `credential.helper` completely with **in-memory Git 2.31+ environment variables**:
    - `GIT_CONFIG_COUNT=1`
    - `GIT_CONFIG_KEY_0=http.https://github.com/.extraheader`
    - `GIT_CONFIG_VALUE_0=AUTHORIZATION: basic <base64(x-access-token:<token>)>`
    - `GIT_TERMINAL_PROMPT=0`
  - Env configuration is passed strictly inside `subprocess.run(..., env=env)` — **zero credential files created on disk**, **zero PAT or Base64 credentials in process arguments (`cmd`)**, and both plaintext `token` and Base64 `basic_auth` are scrubbed by `_sanitize_token_text()` across logs and exceptions, with env keys popped in `finally:`.
- **Verification (`tests/test_stage4_5_ingestion.py::test_security_github_credential_store_and_timeout_cleanup`):** Verified `0` `cognivex_cred_*` temp files exist on disk during simulated clone timeouts and `0` plaintext or Base64 secrets appear in command args or error strings (`PASSED`).

---

## 2. Adversarial Security & Failure Probes (All Verified)

| Security / Failure Vector | Verification Source | Observed Result | Status |
|---|---|---|---|
| **Read Session Write-Cypher Block** | `test_read_session_rejects_write_cypher` (`test_day6_security_and_integration.py`) | `Neo4jManager.run_read()` uses `neo4j.READ_ACCESS` and rejects write queries cleanly | **PASS** |
| **HTTP Security Headers & Ingest Key Guard** | `test_security_headers_and_ingest_key_guard` + Live `/api/health` probe (`task-1764`) | `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, optional `X-Ingest-Key` enforced when configured | **PASS** |
| **Malicious ZIP Archives (ZIP-slip, symlinks, decompression bomb, corrupt archive)** | `test_security_malicious_zips_and_cleanup` + Live `CORRUPT_ZIP` probe (`task-1764`) | Traversal `../../` entries rejected, symlink entries rejected, streamed decompressed byte caps enforced, corrupt archive returns `HTTP 400`, temp staging cleaned | **PASS** |
| **GitHub URL SSRF & Scheme Validation** | Live probes against `/api/ingest/github` (`http://169.254.169.254/secret`, `file:///C:/Windows/System32`, bogus repo) | Rejected immediately with `HTTP 400` without outbound metadata requests or credential prompts | **PASS** |
| **Neo4j Disconnection & Invalid Entities** | `test_disconnected_neo4j_returns_clean_error` + Live `400`/`404` probes | Disconnected Neo4j returns structured `503`; invalid abstraction level returns `400`; nonexistent entity `/api/graph/node/...` and `/api/impact/...` return `404` | **PASS** |
| **AI Provider Timeout / Unavailability** | Live Ollama 60s timeout runs + `test_ai_failure_fallback_preserves_grounded_answer` | Clean fallback to `deterministic-fallback`; graph exploration, search, and impact analysis stay 100% functional | **PASS** |
| **Remote Private GitHub Clone with Real PAT** | External PAT not present in environment | Not tested against live GitHub private API; in-memory header injection unit-tested only | **BLOCKED / NOT VERIFIED** |
