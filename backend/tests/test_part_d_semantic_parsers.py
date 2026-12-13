"""Part D verification tests: TS Compiler API AST, tree-sitter-rust, Python alias resolution, sqlglot DDL, COBOL diagnostics."""

from __future__ import annotations

from pathlib import Path
import tempfile

from app.config import get_settings
from app.ingestion.code_ingestor import ingest_parsed_code_project
from app.ingestion.code_parser import parse_code_artifact
from app.ingestion.graph_ingestor import delete_project_graph
from app.ingestion.parser_service import parse_cobol_program
from app.ingestion.sql_ingestor import ingest_parsed_sql
from app.ingestion.sql_parser import parse_sql_ddl_file
from app.main import db_manager


def test_ts_compiler_api_ast_extraction():
    with tempfile.TemporaryDirectory(prefix="cognivex_ts_") as tmp:
        root = Path(tmp)
        ts_file = root / "server.ts"
        ts_file.write_text(
            "\n".join([
                "import express from 'express';",
                "import { computeTax as taxFn } from './tax';",
                "const app = express();",
                "export class OrderService {",
                "  async processOrder(id: string) {",
                "    function validateInner() { return taxFn(id); }",
                "    return validateInner();",
                "  }",
                "}",
                "app.get('/api/orders', (req, res) => res.json([]));",
                "router.route('/api/clients/:id').get(getClient).patch(updateClient);",
                "const Client = mongoose.model('Client', {});",
                "export function getClient() { return Client.findById('1'); }",
                "export function dispatch(handlers: Record<string, Function>, k: string) {",
                "  return handlers[k]();",
                "}",
            ]) + "\n",
            encoding="utf-8",
        )
        parsed = parse_code_artifact(ts_file, "src/server.ts")
        assert parsed["status"] == "ok"
        assert parsed["extractionMethod"] == "typescript-compiler-api"
        assert any(c["name"] == "OrderService" for c in parsed["classes"])
        fn_quals = {f["qualifiedName"] for f in parsed["functions"]}
        assert "OrderService.processOrder" in fn_quals
        assert "OrderService.processOrder.validateInner" in fn_quals
        assert "dispatch" in fn_quals
        ep_pairs = {(ep["method"], ep["path"]) for ep in parsed["endpoints"]}
        assert ("GET", "/api/orders") in ep_pairs
        assert ("GET", "/api/clients/:id") in ep_pairs
        assert ("PATCH", "/api/clients/:id") in ep_pairs
        assert any(s["table"] == "CLIENT" and s["operation"] == "WRITES" for s in parsed["sqlRefs"])
        assert any(s["table"] == "CLIENT" and s["operation"] == "READS" and s["function"] == "getClient" for s in parsed["sqlRefs"])
        assert len(parsed.get("dynamicCalls") or []) >= 1

        mjs_file = root / "config.mjs"
        mjs_file.write_text("export function loadEnv() { return {}; }\n", encoding="utf-8")
        p_mjs = parse_code_artifact(mjs_file, "src/config.mjs")
        assert p_mjs["status"] == "ok"
        assert p_mjs["functions"][0]["name"] == "loadEnv"


def test_rust_treesitter_ast_extraction():
    with tempfile.TemporaryDirectory(prefix="cognivex_rs_") as tmp:
        rs_file = Path(tmp) / "engine.rs"
        rs_file.write_text(
            "\n".join([
                "use crate::ledger::{Ledger, verify_tx};",
                "mod config;",
                "pub struct Engine { pub id: u64 }",
                "impl Engine {",
                "    pub async fn run(&self) {",
                "        verify_tx();",
                "        println!(\"running\");",
                "    }",
                "}",
                "pub fn main() {}",
            ]) + "\n",
            encoding="utf-8",
        )
        parsed = parse_code_artifact(rs_file, "src/engine.rs")
        assert parsed["status"] == "ok"
        assert parsed["extractionMethod"] == "tree-sitter-rust"
        assert any(c["name"] == "Engine" for c in parsed["classes"])
        run_fn = next(f for f in parsed["functions"] if f["qualifiedName"] == "Engine.run")
        assert run_fn["isAsync"] is True
        assert any(c["target"] == "verify_tx" for c in run_fn["calls"])
        assert any(u["kind"] == "macro_invocation" and "println" in u["name"] for u in parsed["unsupportedConstructs"])


def test_python_cross_module_alias_call_resolution_without_false_matches():
    proj = "PARTD_PY_ALIAS"
    delete_project_graph(db_manager, proj)
    try:
        with tempfile.TemporaryDirectory(prefix="cognivex_py_") as tmp:
            root = Path(tmp)
            (root / "mod_a.py").write_text("def compute():\n    return 1\n", encoding="utf-8")
            (root / "mod_b.py").write_text("def compute():\n    return 2\n", encoding="utf-8")
            (root / "mod_c.py").write_text("def compute():\n    return 3\n", encoding="utf-8")
            (root / "caller.py").write_text(
                "from mod_a import compute as calc_a\n"
                "import mod_b as mb\n"
                "def run():\n"
                "    return calc_a() + mb.compute()\n",
                encoding="utf-8",
            )
            parsed = [parse_code_artifact(root / f, f) for f in ("mod_a.py", "mod_b.py", "mod_c.py", "caller.py")]
            ingest_parsed_code_project(db_manager, parsed, project_name=proj)

            calls = db_manager.run_read(
                """
                MATCH (src:Function {projectName: $proj, sourceFile: 'caller.py', shortName: 'run'})-[:CALLS]->(tgt:Function)
                RETURN tgt.sourceFile AS targetFile, tgt.shortName AS targetName
                ORDER BY targetFile
                """,
                {"proj": proj},
            )
            target_files = {r["targetFile"] for r in calls}
            assert target_files == {"mod_a.py", "mod_b.py"}
            assert "mod_c.py" not in target_files
    finally:
        delete_project_graph(db_manager, proj)


def test_sqlglot_ddl_alter_fk_triggers_functions_and_pg_dump_handling():
    proj = "PARTD_SQL_TEST"
    delete_project_graph(db_manager, proj)
    try:
        with tempfile.TemporaryDirectory(prefix="cognivex_sql_") as tmp:
            sql_file = Path(tmp) / "pg_dump_test.sql"
            sql_file.write_text(
                "\n".join([
                    "SET search_path TO billing;",
                    "CREATE TABLE accounts (id SERIAL PRIMARY KEY, code VARCHAR(16) NOT NULL);",
                    "CREATE TABLE invoices (id SERIAL PRIMARY KEY, acct_id INT NOT NULL);",
                    "ALTER TABLE invoices ADD CONSTRAINT fk_inv_acct FOREIGN KEY (acct_id) REFERENCES accounts(id);",
                    "CREATE VIEW v_acct_inv AS SELECT a.code, i.id FROM accounts a JOIN invoices i ON i.acct_id = a.id;",
                    "CREATE FUNCTION calc_balance(x INT) RETURNS INT AS $$ BEGIN SELECT id FROM invoices; RETURN x; END; $$ LANGUAGE plpgsql;",
                    "CREATE TRIGGER trg_inv_audit AFTER INSERT ON invoices FOR EACH ROW EXECUTE FUNCTION calc_balance();",
                    "COPY accounts (id, code) FROM stdin;",
                    "CREATE EXTENSION IF NOT EXISTS uuid_ossp;",
                ]) + "\n",
                encoding="utf-8",
            )
            parsed = parse_sql_ddl_file(sql_file, "pg_dump_test.sql")
            assert parsed["status"] == "ok"
            assert parsed["dialect"] == "postgres"
            assert any(fk["sourceTable"] == "INVOICES" and fk["targetTable"] == "ACCOUNTS" for fk in parsed["foreignKeys"])
            assert any(tr["name"] == "TRG_INV_AUDIT" and tr["table"] == "INVOICES" for tr in parsed["triggers"])
            assert any(p["name"] == "CALC_BALANCE" and p.get("kind") == "function" for p in parsed["procedures"])
            assert any("uuid_ossp" in (u.get("snippet") or "") for u in parsed["unsupportedStatements"])

            ing = ingest_parsed_sql(db_manager, parsed, project_name=proj)
            assert ing["status"] == "ok"
            assert ing["counts"]["triggers"] == 1
            trig_links = db_manager.run_read(
                "MATCH (t:Table {projectName: $proj, name: 'INVOICES'})-[:HAS_TRIGGER]->(tr:Trigger {name: 'TRG_INV_AUDIT'}) RETURN tr.id AS id",
                {"proj": proj},
            )
            assert len(trig_links) == 1
    finally:
        delete_project_graph(db_manager, proj)


def test_cobol_dialect_diagnostics_for_cics_sqlims_alter_and_goto_depending():
    with tempfile.TemporaryDirectory(prefix="cognivex_cbl_diag_") as tmp:
        cbl = Path(tmp) / "DIALECTDIAG.cbl"
        cbl.write_text(
            "\n".join([
                "       IDENTIFICATION DIVISION.",
                "       PROGRAM-ID. DIALECTDIAG.",
                "       DATA DIVISION.",
                "       WORKING-STORAGE SECTION.",
                "       01  WS-IDX PIC 9 VALUE 1.",
                "       PROCEDURE DIVISION.",
                "       0100-MAIN.",
                "           EXEC CICS RETURN END-EXEC.",
                "           EXEC SQLIMS SELECT SEG1 END-EXEC.",
                "           ALTER 0200-ROUTE TO PROCEED TO 0300-DONE.",
                "           GO TO 0200-ROUTE 0300-DONE DEPENDING ON WS-IDX.",
                "       0200-ROUTE.",
                "           CONTINUE.",
                "       0300-DONE.",
                "           STOP RUN.",
            ]) + "\n",
            encoding="utf-8",
        )
        parsed = parse_cobol_program(cbl, None, get_settings())
        kinds = {c.get("kind") for c in (parsed.get("unsupportedConstructs") or [])}
        assert "EXEC_CICS" in kinds
        assert "EXEC_SQLIMS" in kinds
        assert "ALTER_STATEMENT" in kinds
        assert "GOTO_DEPENDING" in kinds
