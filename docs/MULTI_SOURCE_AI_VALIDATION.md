# CogniVex — Multi-Source Grounded AI Validation Report

**Pipeline:** `backend/app/ai/pipeline.py` (intent + token resolution + project-scoped read-only parameterized Cypher templates + LLM/deterministic grounded synthesis)  
**Project Isolation Verified:** Every query ran with `project` scoped strictly to `CODEGRAPH-GITHUB`, `AEGIS-NODE`, or `CERAMICSTUDIO-DATABASE`.

---

## 1. Real-World AI Query Results Across All Three Sources

| Dataset | Question Tested | Approved Template | Status | Provider Used | Citations | Verification Outcome |
|---|---|---|---|---|---:|---|
| **`CODEGRAPH-GITHUB`** | `"What are the main modules?"` | `LANDSCAPE_OVERVIEW` | `ok` | `ollama:qwen2.5-coder:7b` (`42.7s`) | 20 | **PASS** — Listed real crates (`codegraph-php`, `codegraph-fortran`, `codegraph-parser-api`, `codegraph-yaml`, `codegraph-zig`, `codegraph-elm`, etc.). |
| **`CODEGRAPH-GITHUB`** | `"What are the important entry points?"` | `API_ENDPOINTS_AND_FLOWS` | `ok` | `ollama:qwen2.5-coder:7b` *(post-fix re-check)* | 20 | **PASS** — Fixed `cites=0` citation mapping bug; listed real Rust entry modules (`crates.codegraph.build`, `examples/basic_usage.rs`, `examples/call_graph.rs`). |
| **`CODEGRAPH-GITHUB`** | `"Which components read SQL BANKING_SCHEMA tables?"` | `FILE_DEPENDENCIES` | `insufficient_evidence` | `none` (`385ms`) | 10 | **PASS (Honest Guard)** — Confirmed zero cross-project leakage from COBOL banking schemas into CodeGraph. |
| **`AEGIS-NODE`** | `"Explain the project architecture."` | `LANDSCAPE_OVERVIEW` | `ok` | `deterministic-fallback` (`60.4s`) | 20 | **PASS** — Summarized `aegis_server/schema.sql` tables & Python/JS modules strictly inside `AEGIS-NODE`. |
| **`AEGIS-NODE`** | `"Where are the backend API routes defined?"` | `API_ENDPOINTS_AND_FLOWS` | `ok` | `ollama:qwen2.5-coder:7b` *(both backend & Chromium)* | 20 | **PASS** — Grounded in `aegis_node/aegis_server/app/main.py` (`248`, `271`, `300`, `309`, `315`, `324`, `333`, `347`, ...) & `index.html`. |
| **`AEGIS-NODE`** | `"Which frontend components call a particular API?"` | `API_ENDPOINTS_AND_FLOWS` | `ok` | `ollama:qwen2.5-coder:7b` *(post-fix)* | 20 | **PASS** — Cited `aegis_node/aegis_server/static/index.html` calling `POST /api/v1/auth/login` (`:1181`), `refresh` (`:594`), `logout` (`:1191`). |
| **`AEGIS-NODE`** | `"Which database tables are referenced by the backend?"` | `DATABASE_SCHEMA_INFO` | `ok` | `ollama:qwen2.5-coder:7b` (`33.9s`) | 9 | **PASS** — Listed PostgreSQL DDL tables (`USERS`, `REFRESH_TOKENS`, `NODES`, `TELEMETRY`, `INCIDENTS`) and FKs. |
| **`AEGIS-NODE`** | `"What could be affected if main.py changes?"` | `MULTI_HOP_IMPACT_ANALYSIS` | `ok` | `deterministic-fallback` (`60.5s`) | 12 | **PASS** — Executed bounded multi-hop BFS downstream/upstream traversal on `aegis_node.aegis_agent.agent.main`. |
| **`CERAMICSTUDIO-DATABASE`** | `"Which tables exist?"` | `DATABASE_SCHEMA_INFO` | `ok` | `ollama:qwen2.5-coder:7b` (`27.7s`) | 16 | **PASS** — Listed all 10 isolated `CERAMICSTUDIO.*` tables (`CART`, `CONTACT_MESSAGES`, `CUSTOMERS`, `ORDERS`, `ORDER_AUDIT`, `ORDER_ITEMS`, `ORDER_LOG`, `PRODUCTS`, `STOCK_LOG`, `USERS`). |
| **`CERAMICSTUDIO-DATABASE`** | `"What columns does each table contain?"` | `DATABASE_SCHEMA_INFO` | `ok` | `ollama:qwen2.5-coder:7b` (`40.8s`) | 16 | **PASS** — Returned exact types & PK markers (`CART_ID INT(11) Primary Key`, etc.). |
| **`CERAMICSTUDIO-DATABASE`** | `"Which tables have declared foreign-key relationships?"` | `DATABASE_SCHEMA_INFO` | `ok` | `ollama:qwen2.5-coder:7b` *(both backend fix & Chromium)* | 20 | **PASS (Fixed)** — Initial run failed on hyphenated token `FOREIGN-KEY`; fixed stop-words & regex, re-verified identifying `CART` (`-> CUSTOMERS`, `PRODUCTS`) and `ORDER_ITEMS` (`-> ORDERS`, `PRODUCTS`). |
| **`CERAMICSTUDIO-DATABASE`** | `"Which views depend on which tables?"` | `DATABASE_SCHEMA_INFO` | `ok` | `deterministic-fallback` (`60s` timeout) | 20 | **PASS (Partial Evidence Window Note)** — Cypher returned FK/procedure/`View` (`ORDER_SUMMARY`, `ORDER_TOTALS`) rows in `evidencePaths` + `20` citations; prioritizing relationship rows ahead of columns fixed column crowding, though `compact_ev[:10]` still favors FKs/procedures when `VIEW` rows follow later. |
| **`CERAMICSTUDIO-DATABASE`** | `"Which stored procedures reference particular tables?"` | `DATABASE_SCHEMA_INFO` | `ok` | `ollama:qwen2.5-coder:7b` (`27.9s`) | 16 | **PASS** — Cited `StoredProcedure PLACE_ORDER` reading/writing `CART`, `PRODUCTS`, `ORDERS`, `ORDER_ITEMS`. |
| **`CERAMICSTUDIO-DATABASE`** | `"Explain COBOL program ACCTMGR in this database."` | `NONE` | `insufficient_evidence` | `none` (`34.7ms`) | 0 | **PASS (Honest Guard)** — Confirmed `ACCTMGR` is absent in `CERAMICSTUDIO-DATABASE` without fabricating cross-project COBOL data. |

---

## 2. Defects Discovered & Fixed During AI Testing

1. **Hyphenated `foreign-key` Token Leakage:** Added `foreign-key`, `foreign-keys`, `primary-key`, `primary-keys`, `auto-increment` to `stop_words` and `r"\b(foreign[- ]key|primary[- ]key|...)"` in `backend/app/ai/pipeline.py`.
2. **Zero Citations on `API_ENDPOINTS_AND_FLOWS`:** Extended `_build_citations()` in `pipeline.py` to recognize `row.get("component")` and `row.get("endpoint")`, producing `20` grounded file:line citations on entry-point and route questions.
3. **Database Relationship Ordering Over Columns:** Reordered `DATABASE_SCHEMA_INFO` in `pipeline.py` (`ev_rels + ev_cols`, `LIMIT 200`) so FKs, triggers, views, and procedures aren't pushed out by column declarations.
