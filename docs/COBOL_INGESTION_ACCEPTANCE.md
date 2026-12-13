# CogniVex — COBOL & SQL Ingestion Acceptance Report

**Parser Engine:** `cognivex-cobol-parser.jar` (`proleap-cobol-parser v2.4.0` / ANTLR4 COBOL-85 + custom `CobolAstExporter.java`) + Python `parser_service.py` & `sql_parser.py`

---

## 1. Real COBOL Sample & Edge-Case Verification

| Test Area | Source Evidence Exercised | Verified Outcome | Status |
|---|---|---|---|
| **Bundled 5-Program Banking Core + SQL** | `BATCHSET.cbl`, `ACCTMGR.cbl`, `RATECALC.cbl`, `RPTGEN.cbl`, `AUDITLOG.cbl`, `CUSTCOPY.cpy`, `LOANCOPY.cpy`, `BANKING_SCHEMA.sql` | `217` nodes, `452` edges (`5` Programs, `12` Sections, `12` Paragraphs, `145` Variables, `10` BusinessRules, `6` Files, `2` Copybooks, `3` SQL Tables, `14` Columns, `1` View, `1` StoredProcedure) | **PASS** |
| **COBOL Execution Semantics** | Sections & paragraphs in all `5` samples + `edge_cases/` | Sections tagged `COBOL_SECTION`, paragraphs tagged `COBOL_PARAGRAPH` (not conflated with conventional functions); `PERFORM` & `PERFORMS` direction accurate (`CALLER -> TARGET`) | **PASS** |
| **Nested Copybooks (`OUTERCPY` -> `INNERCPY`)** | Live folder ingestion (`verify_day2_3_4_6.py`: `IMSBRIDGE.cbl` -> `OUTERCPY.cpy` -> `INNERCPY.cpy`) | Multi-directory copybook resolver locates nested copybooks; extracted variables `['INNER-FLAG', 'OUTER-AMT', 'OUTER-REC', 'WS-NEXT-PGM']` linked cleanly to `prog:IMSBRIDGE` | **PASS** |
| **Original vs Expanded Provenance & `COPY REPLACING`** | `test_day2_ingestion.py::test_cobol_semantic_provenance_conditions_dynamic_call_and_perform_thru` | Original `sourceFile`/`startLine` kept separate from ProLeap `expandedStartLine`; when `COPY ... REPLACING` alters line structure, non-guaranteed lines report `provenanceStatus="unavailable"` rather than fabricated offsets | **PASS** |
| **Preserved Condition Whitespace** | `ACCTMGR.cbl`, `RATECALC.cbl`, `BATCHSET.cbl` | Reconstructed token spacing preserves readable expressions (`ACCT-BALANCE < WS-MIN-BALANCE`, `TXN-AMT > WS-HIGH-VALUE-THRESHOLD`) instead of collapsed `ctx.getText()` strings | **PASS** |
| **Dynamic `CALL` vs Static `CALL`** | `test_day2_ingestion.py`, `IMSBRIDGE.cbl` (`CALL WS-NEXT-PGM`) | Static `CALL 'ACCTMGR'` creates `(Program)-[:CALLS]->(Program)`; unresolved identifier `CALL WS-NEXT-PGM` creates `(Paragraph/Program)-[:DYNAMIC_CALLS]->(DynamicCallTarget)` (`resolutionStatus="dynamic_unresolved"`) rather than a false `Program` edge | **PASS** |
| **`PERFORM A THRU B` Range Semantics** | `test_day2_ingestion.py` | Records ordered intermediate paragraph traversal alongside endpoint range instead of treating only `A` and `B` as isolated jumps | **PASS** |
| **`EXEC SQL`, `EXEC SQLIMS`, `EXEC CICS`** | `CobolAstExporter.java` lines 781–792 + live `IMSBRIDGE.cbl` test (`verify_day2_3_4_6.py`) | Valid `EXEC SQL ... FROM <schema>.<table>` links to SQL schema `Table`/`View`; `EXEC SQLIMS` and `EXEC CICS` are detected and recorded safely without creating bogus SQL tables (`tbl_cnt == 0`) or claiming CICS/IMS semantic support | **PASS (Safe Diagnostic Handling)** |
| **Multi-Source Ingestion (`Files`, `Folder`, `ZIP`, `Public GitHub`)** | `verify_day2_3_4_6.py` + `test_stage4_5_ingestion.py` + SSRF/malformed probes | Folder upload retains relative paths; corrupt ZIP returns `400`; repeated ingestion yields identical stats (`14` nodes / `22` edges -> `14` nodes / `22` edges, idempotent); SSRF & unsupported URL schemes blocked (`400`) | **PASS** *(Private GitHub remote PAT clone BLOCKED — no external PAT)* |

---

## 2. Disclosed COBOL Dialect Limitations (Verified in `CobolAstExporter.java`)

1. ProLeap `v2.4.0` implements an **ANTLR4 COBOL-85 grammar** (`FIXED`, `TANDEM`, `VARIABLE` format detection via `parser_service.py`). Non-COBOL-85 vendor extensions, preprocessor `REPLACE`, or deeply dynamic pointer/OO-COBOL constructs can trigger ProLeap syntax warnings/errors and are rejected/reported cleanly in per-file ingestion diagnostics rather than fabricated.
2. Embedded `EXEC CICS` and `EXEC SQLIMS` blocks are surfaced in parser metadata / statement diagnostics only—**CICS transaction screen/commarea control-flow and IMS DL/I PCB hierarchy semantics are explicitly NOT SUPPORTED**.
3. Unconditional `GO TO` / `ALTER` fall-through control-flow quirks beyond structured `PERFORM` / `PERFORM THRU` are excluded from `PERFORMS` relationship extraction to avoid misleading call graphs.
