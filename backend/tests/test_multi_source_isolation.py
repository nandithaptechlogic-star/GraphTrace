"""Regression tests for multi-language parsing, strict project isolation, and MariaDB secret redaction."""

from __future__ import annotations

from pathlib import Path
import tempfile

from app.config import get_settings
from app.ingestion.code_parser import parse_code_artifact
from app.ingestion.mariadb_ingestor import _redact_secret, ingest_mariadb_schema, MariaDBIngestionError
from app.ingestion.project_ingestor import discover_and_ingest_project
from app.main import app, db_manager
from tests.auth_helper import authenticated_client


def test_code_parser_python_js_rust_and_error_handling():
    with tempfile.TemporaryDirectory(prefix="cognivex_parse_") as tmp:
        root = Path(tmp)
        py_ok = root / "app.py"
        py_ok.write_text(
            "from fastapi import FastAPI\n"
            "app = FastAPI()\n"
            "@app.get('/api/items')\n"
            "def list_items():\n"
            "    return helper()\n"
            "def helper():\n"
            "    return []\n",
            encoding="utf-8",
        )
        py_bad = root / "broken.py"
        py_bad.write_text("def broken(:\n    pass\n", encoding="utf-8")

        html_js = root / "index.html"
        html_js.write_text(
            "<html><body><script>\nfetch('/api/items');\n</script></body></html>",
            encoding="utf-8",
        )

        rs_ok = root / "main.rs"
        rs_ok.write_text(
            "use crate::parser;\n"
            "pub struct Node { pub id: u64 }\n"
            "pub fn main() {}\n",
            encoding="utf-8",
        )

        kt_unsupported = root / "Sample.kt"
        kt_unsupported.write_text("class Sample {}", encoding="utf-8")

        p1 = parse_code_artifact(py_ok, "app.py")
        assert p1["status"] == "ok"
        assert p1["language"] == "Python"
        assert len(p1["endpoints"]) == 1 and p1["endpoints"][0]["path"] == "/api/items"
        assert any(fn["name"] == "list_items" for fn in p1["functions"])

        p_bad = parse_code_artifact(py_bad, "broken.py")
        assert p_bad["status"] == "error"
        assert "SyntaxError" in p_bad["error"]

        p_js = parse_code_artifact(html_js, "index.html")
        assert p_js["status"] == "ok"
        assert any(c["path"] == "/api/items" for c in p_js["apiCalls"])

        p_rs = parse_code_artifact(rs_ok, "main.rs")
        assert p_rs["status"] == "ok"
        assert p_rs["isEntryPoint"] is True
        assert any(c["name"] == "Node" for c in p_rs["classes"])

        p_kt = parse_code_artifact(kt_unsupported, "Sample.kt")
        assert p_kt["status"] == "skipped"


def test_project_namespace_isolation_and_scoped_queries():
    settings = get_settings()
    client = authenticated_client(app, role="operator")

    def _cleanup():
        with db_manager.write_session() as s:
            s.run(
                "MATCH (n) WHERE n.projectName IN ['PROJ_ALPHA', 'PROJ_BETA'] "
                "OR n.id IN ['sys:PROJ_ALPHA', 'sys:PROJ_BETA'] DETACH DELETE n"
            )

    _cleanup()
    try:
        with tempfile.TemporaryDirectory(prefix="cognivex_iso_") as tmp:
            a_dir = Path(tmp) / "alpha"
            b_dir = Path(tmp) / "beta"
            a_dir.mkdir()
            b_dir.mkdir()

            (a_dir / "schema.sql").write_text(
                "CREATE TABLE USERS (id INT PRIMARY KEY, email VARCHAR(64));",
                encoding="utf-8",
            )
            (a_dir / "main.py").write_text(
                "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/alpha/users')\ndef get_users():\n    return 'SELECT * FROM USERS'\n",
                encoding="utf-8",
            )

            (b_dir / "schema.sql").write_text(
                "CREATE TABLE USERS (id INT PRIMARY KEY, badge VARCHAR(32));",
                encoding="utf-8",
            )
            (b_dir / "server.rs").write_text(
                "pub fn main() {}\n",
                encoding="utf-8",
            )

            r_a = discover_and_ingest_project(db_manager, a_dir, settings, origin="zip", explicit_system="PROJ_ALPHA")
            r_b = discover_and_ingest_project(db_manager, b_dir, settings, origin="zip", explicit_system="PROJ_BETA")
            assert r_a["succeeded"] == 2 and r_b["succeeded"] == 2

            # Zero cross-project edges
            cross = db_manager.run_read(
                "MATCH (a)-[r]->(b) "
                "WHERE a.projectName IN ['PROJ_ALPHA', 'PROJ_BETA'] "
                "AND b.projectName IN ['PROJ_ALPHA', 'PROJ_BETA'] "
                "AND a.projectName <> b.projectName "
                "RETURN count(r) AS cnt"
            )[0]["cnt"]
            assert cross == 0

            st_a = client.get("/api/graph/stats?project=PROJ_ALPHA").json()
            st_b = client.get("/api/graph/stats?project=PROJ_BETA").json()
            assert st_a["nodesByType"].get("Endpoint") == 1
            assert st_b["nodesByType"].get("Endpoint") is None

            ov_a = client.get("/api/graph/overview?level=system&system_id=PROJ_ALPHA").json()
            assert all(n["properties"].get("projectName") == "PROJ_ALPHA" for n in ov_a["nodes"] if n["nodeType"] != "Enterprise")

            ai_res = client.post("/api/ai/query", json={"question": "Where are the backend API routes defined?", "project": "PROJ_ALPHA"}).json()
            assert ai_res["status"] == "ok"
            assert "/alpha/users" in ai_res["answer"] or any("alpha" in str(c).lower() for c in ai_res["citations"])
    finally:
        _cleanup()


def test_mariadb_error_redacts_password():
    sentinel = "SecretDbPass_XYZ_987"
    redacted = _redact_secret(f"Access denied using password '{sentinel}'", sentinel)
    assert sentinel not in redacted
    try:
        ingest_mariadb_schema(
            db_manager,
            host="127.0.0.1",
            port=3399,
            user="nobody",
            password=sentinel,
            database="invalid_db_test",
        )
        assert False, "Expected MariaDBIngestionError"
    except MariaDBIngestionError as exc:
        assert sentinel not in str(exc)
