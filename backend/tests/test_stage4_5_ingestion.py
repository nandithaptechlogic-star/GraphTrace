"""Stage 4 & Stage 5 verification tests: SQL DDL, copybooks, ZIP, folder, and GitHub guards."""

from __future__ import annotations

import io
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient

from app.main import app, db_manager

SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"
EDGE_DIR = SAMPLES_DIR / "edge_cases"


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_samples_with_sql_ddl_and_exec_sql_linking():
    with db_manager.write_session() as s:
        s.run("MATCH (n) DETACH DELETE n")

    client = TestClient(app)
    res = client.post("/api/ingest/samples", data={"include_schemas": "true"})
    assert res.status_code == 200
    body = res.json()
    assert body["succeeded"] >= 6  # 5 COBOL programs + BANKING_SCHEMA.sql

    # Verify Table, Column, FK REFERENCES, View, StoredProcedure
    tables = db_manager.run_read(
        "MATCH (t:Table) RETURN t.name AS name, t.primaryKeys AS pks ORDER BY name"
    )
    table_names = {r["name"] for r in tables}
    assert {"CUSTOMER_TBL", "ACCOUNT_MASTER", "LOAN_LEDGER"}.issubset(table_names)

    fks = db_manager.run_read(
        """
        MATCH (a:Table)-[r:REFERENCES]->(b:Table)
        RETURN a.name AS src, b.name AS tgt, r.constraintName AS cname
        """
    )
    assert any(r["src"] == "ACCOUNT_MASTER" and r["tgt"] == "CUSTOMER_TBL" for r in fks)
    assert any(r["src"] == "LOAN_LEDGER" and r["tgt"] == "ACCOUNT_MASTER" for r in fks)

    views = db_manager.run_read("MATCH (v:View)-[:READS]->(t:Table) RETURN v.name AS v, t.name AS t")
    assert any(r["v"] == "V_ACTIVE_LOAN_EXPOSURE" and r["t"] == "LOAN_LEDGER" for r in views)

    procs = db_manager.run_read("MATCH (sp:StoredProcedure) RETURN sp.name AS name")
    assert any(r["name"] == "SP_REFRESH_LOAN_STATUS" for r in procs)

    # Verify Copybook INCLUDES relationships from COBOL AST
    copies = db_manager.run_read(
        "MATCH (p:Program)-[:INCLUDES]->(c:Copybook) RETURN p.programId AS prog, c.name AS cb"
    )
    assert any(r["prog"] == "ACCTMGR" and r["cb"] == "CUSTCOPY" for r in copies)

    # Upload SQLDIALECT.cbl and verify EXEC SQL extraction links to Table CUSTOMER_TBL
    sql_cobol = (EDGE_DIR / "SQLDIALECT.cbl").read_bytes()
    up = client.post(
        "/api/ingest/files",
        files=[("files", ("SQLDIALECT.cbl", sql_cobol, "text/plain"))],
        data={"system_name": "BANKING-SQL", "origin": "upload"},
    )
    assert up.status_code == 200
    assert up.json()["succeeded"] == 1

    exec_sql_links = db_manager.run_read(
        """
        MATCH (p:Program {programId: 'SQLDIALECT'})-[r:READS|WRITES]->(t:Table {name: 'CUSTOMER_TBL'})
        RETURN type(r) AS rel, r.relationshipOrigin AS origin
        """
    )
    assert len(exec_sql_links) >= 1
    assert any(r["origin"] == "cobol_exec_sql" for r in exec_sql_links)


def test_zip_ingestion_and_security_limits():
    client = TestClient(app)

    # Valid nested ZIP with COBOL, SQL, excluded node_modules, and unsupported .txt
    audit_bytes = (SAMPLES_DIR / "AUDITLOG.cbl").read_bytes()
    sql_bytes = (SAMPLES_DIR / "BANKING_SCHEMA.sql").read_bytes()
    z_bytes = _make_zip_bytes(
        {
            "legacy-app/src/AUDITLOG.cbl": audit_bytes,
            "legacy-app/ddl/BANKING_SCHEMA.sql": sql_bytes,
            "legacy-app/node_modules/ignored.cbl": audit_bytes,
            "legacy-app/README.txt": b"readme",
        }
    )
    res = client.post(
        "/api/ingest/zip",
        files={"file": ("legacy-app.zip", z_bytes, "application/zip")},
        data={"system_name": "ZIP-BANK"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["origin"] == "zip"
    assert body["succeeded"] >= 2
    assert body["skippedUnsupportedCount"] >= 1

    # ZIP-slip traversal attempt must be rejected with 400
    slip_bytes = _make_zip_bytes({"../../evil.cbl": audit_bytes})
    res_slip = client.post(
        "/api/ingest/zip",
        files={"file": ("evil.zip", slip_bytes, "application/zip")},
    )
    assert res_slip.status_code == 400
    assert "unsafe" in res_slip.json()["detail"].lower() or "path" in res_slip.json()["detail"].lower()

    # Corrupt archive must be rejected cleanly with 400
    res_bad = client.post(
        "/api/ingest/zip",
        files={"file": ("corrupt.zip", b"not-a-valid-zip-payload", "application/zip")},
    )
    assert res_bad.status_code == 400


def test_folder_upload_with_relative_paths():
    client = TestClient(app)
    audit_bytes = (SAMPLES_DIR / "AUDITLOG.cbl").read_bytes()
    res = client.post(
        "/api/ingest/files",
        files=[("files", ("AUDITLOG.cbl", audit_bytes, "text/plain"))],
        data={"relative_paths": ["folder-proj/cobol/AUDITLOG.cbl"], "origin": "folder"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["origin"] == "folder"
    assert body["succeeded"] == 1


def test_github_url_validation_and_secret_masking():
    client = TestClient(app)

    # Disallow non-GitHub / non-HTTPS scheme
    bad_scheme = client.post(
        "/api/ingest/github",
        json={"repo_url": "file:///C:/Windows/System32"},
    )
    assert bad_scheme.status_code == 400

    non_github = client.post(
        "/api/ingest/github",
        json={"repo_url": "https://example.com/org/repo"},
    )
    assert non_github.status_code == 400

    # Non-existent repo with secret token must NEVER leak token in error payload
    secret_pat = "ghp_TESTSECRETTOKEN1234567890"
    nonexistent = client.post(
        "/api/ingest/github",
        json={
            "repo_url": "https://github.com/cognivex-invalid-org-check/nonexistent-repo-xyz-99999",
            "access_token": secret_pat,
        },
    )
    assert nonexistent.status_code == 400
    assert secret_pat not in nonexistent.text

    # Re-seed clean enterprise baseline with COBOL + SQL DDL + Copybooks for UI/E2E
    with db_manager.write_session() as s:
        s.run("MATCH (n) DETACH DELETE n")
    seed = client.post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200
