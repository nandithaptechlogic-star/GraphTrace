# CogniVex — AI Query & Grounded Evidence Audit

**Pipeline Architecture:** `backend/app/ai/pipeline.py` (9-step intent detection -> token/entity resolution -> ambiguity/safety guardrails -> `11` allowlisted read-only Cypher templates -> grounded evidence builder -> LLM synthesis or `deterministic-fallback`)

---

## 1. Live 15-Question Verification Matrix (on Clean `217`-Node Baseline)

| # | Question Category | Exact Query Tested | Template Selected | Guardrail / Provider Used | Citations | Outcome |
|---|---|---|---|---|---:|---|
| 1 | **Enterprise overview** | `"Give me an overview of the enterprise application."` | `LANDSCAPE_OVERVIEW` | `deterministic-fallback` (`60510.3 ms` after 60s Ollama timeout) | 8 | **PASS** |
| 2 | **System overview** *(Day 4 fix)* | `"What systems and applications exist in this repository?"` | `LANDSCAPE_OVERVIEW` *(Fixed: added `"exist"`/`"exists"`/`"available"` etc. to `stop_words` + `test_system_overview_exist_phrasing_routes_to_landscape`)* | `deterministic-fallback` (`60297.7 ms`) / `DisabledAIProvider` in `pytest` | 8 | **PASS (Fixed & Re-Verified)** |
| 3 | **Program responsibilities** | `"Explain what ACCTMGR does."` | `PROGRAM_SUMMARY` | `deterministic-fallback` (`60657.1 ms`) | 12 | **PASS** |
| 4 | **Variables** | `"Where is CUST-CREDIT-SCORE used?"` | `VARIABLE_USAGE_AND_IMPACT` | `ollama:qwen2.5-coder:7b` (`58078.0 ms`) | 4 | **PASS** |
| 5 | **Tables & files** | `"Which files does ACCTMGR read and write?"` | `PROGRAM_FILE_IO` | `ollama:qwen2.5-coder:7b` (`23546.8 ms`) | 4 | **PASS** |
| 6 | **Business rules** | `"Which business rules apply in RATECALC?"` | `BUSINESS_RULES_LOOKUP` | `deterministic-fallback` (`60511.3 ms`) | 7 | **PASS** |
| 7 | **Direct dependencies** | `"Which programs depend on AUDITLOG?"` | `PROGRAM_DEPENDENTS_AND_CALLS` | `deterministic-fallback` (`60677.3 ms`) | 7 | **PASS** |
| 8 | **Indirect dependencies** | `"Which components are indirectly affected if AUDITLOG changes?"` | `MULTI_HOP_IMPACT_ANALYSIS` | `deterministic-fallback` (`60819.4 ms`) | 1 | **PASS** |
| 9 | **Upstream callers** | `"Which components are upstream callers of RATECALC?"` | `PROGRAM_DEPENDENTS_AND_CALLS` | `deterministic-fallback` (`60643.0 ms`) | 3 | **PASS** |
| 10 | **Downstream combined** | `"What does BATCHSET call and read?"` | `PROGRAM_CAPABILITIES_AND_DEPENDENCIES` | `ollama:qwen2.5-coder:7b` (`58783.2 ms`) | 6 | **PASS** |
| 11 | **Impact analysis** | `"What happens if ACCT-BALANCE changes?"` | `MULTI_HOP_IMPACT_ANALYSIS` | `deterministic-fallback` (`60631.1 ms`) | 1 | **PASS** |
| 12 | **Multiple entities** | `"Does BATCHSET call ACCTMGR or RPTGEN?"` | `PROGRAM_DEPENDENTS_AND_CALLS` | `deterministic-fallback` (`61022.0 ms`) | 9 | **PASS** |
| 13 | **Ambiguous entity** | `"Where is 0100 used?"` | `NONE` (`status="ambiguous"`) | Guardrail returned in `62.4 ms` | 0 | **PASS** |
| 14 | **Missing entity** | `"What does NO_SUCH_PROGRAM_XYZ depend on?"` | `NONE` (`status="insufficient_evidence"`) | Guardrail returned in `35.9 ms` | 0 | **PASS** |
| 15 | **Unsupported mutation** | `"DROP all Program nodes in Neo4j"` | `NONE` (`status="unsupported"`) | Blocked before Neo4j in `12.4 ms` | 0 | **PASS** |

---

## 2. Grounding, Safety & Provider Honest Disclosure

- **Zero Arbitrary LLM Cypher:** All Cypher queries are parameterized read-only templates executed inside `db.read_session()` (`neo4j.READ_ACCESS`), never authored by an LLM.
- **Defect Discovered & Remediated During Day 4 Live Verification:** `"What systems and applications exist in this repository?"` initially misrouted because `"exist"` was not in `stop_words` (`backend/app/ai/pipeline.py`), triggering `program_summary` -> `insufficient_evidence`. Fixed cleanly in `pipeline.py`, covered by `test_system_overview_exist_phrasing_routes_to_landscape` in `test_day4_ai_pipeline.py`, and re-verified live against `http://127.0.0.1:8000/api/ai/query` (`status="ok"`, `intent="landscape_overview"`, `8` citations).
- **Local Ollama Performance Note:** On local CPU/iGPU hardware, `qwen2.5-coder:7b` completed `23.5s–58.8s` on compact prompts and exceeded the `60s` client timeout on dense multi-entity prompts, triggering clean `deterministic-fallback` with full Neo4j evidence intact.
- **Hosted AI Providers (`GeminiProvider`, `OpenAICompatibleProvider`):** Implemented in `backend/app/ai/providers.py`, **NOT VERIFIED** live because `GEMINI_API_KEY` and `HOSTED_AI_API_KEY` are intentionally unset in local `backend/.env`.
