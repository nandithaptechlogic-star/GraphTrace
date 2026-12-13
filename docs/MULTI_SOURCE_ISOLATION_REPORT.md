# Multi-Source Isolation Report — CogniVex

## Verified Namespace Isolation Guarantees
1. **COBOL Project-Scoped IDs (`graph_ingestor.py`):** All COBOL entities (`Program`, `Section`, `Paragraph`, `Variable`, `Copybook`, `File`, `BusinessRule`, `DynamicCallTarget`) and relationships are scoped by `projectName` (e.g., `prog:PROJ_A:DUPPROG` vs `prog:PROJ_B:DUPPROG`).
2. **Scoped EXEC SQL & Cleanup:** `EXEC SQL` table resolution and `delete_project_graph(db, project_name)` operate strictly within `projectName`.
3. **Polyglot & SQL DDL Isolation (`code_ingestor.py`, `sql_ingestor.py`):** Module, Class, Function, Endpoint, Table, View, StoredProcedure, and Trigger IDs include project prefix + relative path / schema-qualified name (`table:PROJ:SCHEMA.TABLE`).
4. **Regression Evidence:**
   - `test_phase1_cobol_project_isolation.py` (2 passed): Verified two COBOL projects with identical `PROGRAM-ID`, copybooks, files, and tables remain isolated across ingestion, re-ingestion, and deletion.
   - `test_multi_source_isolation.py` (3 passed): Verified `PROJ_ALPHA` vs `PROJ_BETA` schema/code isolation and project-scoped search.
   - `test_rbac_and_security.py`: Verified project-scoped operators are blocked (`403`) from mutating out-of-scope namespaces.
