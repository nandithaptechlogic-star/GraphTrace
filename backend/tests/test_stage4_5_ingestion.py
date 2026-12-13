"""Stage 4 & Stage 5 verification tests: SQL DDL, copybooks, ZIP, folder, and GitHub guards."""

from __future__ import annotations

import io
from pathlib import Path
import zipfile

from app.main import app, db_manager
from tests.auth_helper import authenticated_client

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

    client = authenticated_client(app, role="operator")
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
    client = authenticated_client(app, role="operator")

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
    client = authenticated_client(app, role="operator")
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
    client = authenticated_client(app, role="operator")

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


def _build_spoofed_zip_bomb(payload_bytes: bytes, entry_name: str = "bomb.txt", declared_size: int = 10) -> bytes:
    """Create a valid deflate ZIP whose local & central headers lie about uncompressed file_size."""
    import struct

    raw_buf = bytearray(_make_zip_bytes({entry_name: payload_bytes}))
    fake_le = struct.pack("<I", declared_size)
    # Local file header (starts at 0): uncompressed_size at offset 22..26
    assert raw_buf[:4] == b"PK\x03\x04"
    raw_buf[22:26] = fake_le
    # Central directory header: uncompressed_size at offset +24..+28
    cd_idx = raw_buf.index(b"PK\x01\x02")
    raw_buf[cd_idx + 24 : cd_idx + 28] = fake_le
    return bytes(raw_buf)


def test_security_malicious_zips_and_cleanup(tmp_path):
    import tempfile

    client = authenticated_client(app, role="operator")
    before_zips = set(Path(tempfile.gettempdir()).glob("cognivex_zip_*"))

    # 1. Symlink entry rejected cleanly
    sym_buf = io.BytesIO()
    with zipfile.ZipFile(sym_buf, "w") as zf:
        zi = zipfile.ZipInfo("nested/evil_link.cbl")
        zi.create_system = 3
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, "/etc/passwd")
    r_sym = client.post("/api/ingest/zip", files={"file": ("sym.zip", sym_buf.getvalue(), "application/zip")})
    assert r_sym.status_code == 400
    assert "symlink" in r_sym.json()["detail"].lower()

    # 2a. Spoofed file_size header bomb (declared 10 bytes vs 6 MB stream) rejected cleanly with 400
    bomb_bytes = _build_spoofed_zip_bomb(b"A" * (6 * 1024 * 1024), entry_name="fake_small.cbl", declared_size=10)
    with zipfile.ZipFile(io.BytesIO(bomb_bytes)) as check_zf:
        assert check_zf.infolist()[0].file_size == 10
    r_bomb = client.post("/api/ingest/zip", files={"file": ("spoof_bomb.zip", bomb_bytes, "application/zip")})
    assert r_bomb.status_code == 400

    # 2b. Single compressed >5 MB entry caught by per-file extraction limit
    big_single = _make_zip_bytes({"huge.cbl": b"A" * (6 * 1024 * 1024)})
    r_big = client.post("/api/ingest/zip", files={"file": ("big_single.zip", big_single, "application/zip")})
    assert r_big.status_code == 400
    assert "limit" in r_big.json()["detail"].lower()

    # 3. Multi-file >50 MB streamed total decompression bomb (11 entries x 4.8 MB = 52.8 MB)
    multi_entries = {f"dir/chunk_{i}.txt": b"Z" * (4_800_000) for i in range(11)}
    r_multi = client.post(
        "/api/ingest/zip",
        files={"file": ("multi_bomb.zip", _make_zip_bytes(multi_entries), "application/zip")},
    )
    assert r_multi.status_code == 400
    assert "50 mb" in r_multi.json()["detail"].lower() or "limit" in r_multi.json()["detail"].lower()

    # 4. File count > 1000 rejected cleanly
    many_entries = {f"f_{i}.txt": b"x" for i in range(1005)}
    r_many = client.post(
        "/api/ingest/zip",
        files={"file": ("many.zip", _make_zip_bytes(many_entries), "application/zip")},
    )
    assert r_many.status_code == 400

    # Verify zero leaked extraction temp directories after partial/aborted extractions
    after_zips = set(Path(tempfile.gettempdir()).glob("cognivex_zip_*"))
    assert len(after_zips - before_zips) == 0


def test_security_github_credential_store_and_timeout_cleanup(monkeypatch):
    import base64
    import subprocess
    import tempfile

    client = authenticated_client(app, role="operator")

    # Leading hyphen branch attempt rejected
    r_branch = client.post(
        "/api/ingest/github",
        json={"repo_url": "https://github.com/octocat/Hello-World", "branch": "--upload-pack=calc"},
    )
    assert r_branch.status_code == 400

    secret = "ghp_SUPERSECRETTOKEN_12345"
    basic_b64 = base64.b64encode(f"x-access-token:{secret}".encode("utf-8")).decode("ascii")
    observed = {}
    before_creds = set(Path(tempfile.gettempdir()).glob("cognivex_cred_*"))

    def fake_timeout_run(cmd, capture_output=True, text=True, timeout=60, env=None):
        observed["cmd"] = list(cmd)
        observed["env"] = dict(env or {})
        observed["cred_files_during_exec"] = list(Path(tempfile.gettempdir()).glob("cognivex_cred_*"))
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=timeout)

    monkeypatch.setattr(subprocess, "run", fake_timeout_run)
    r_to = client.post(
        "/api/ingest/github",
        json={"repo_url": "https://github.com/octocat/PrivateRepo", "access_token": secret},
    )
    assert r_to.status_code == 400
    assert secret not in r_to.text
    assert basic_b64 not in r_to.text
    # Ensure neither PAT nor encoded auth appeared in command-line args or plaintext NTFS files
    assert all(secret not in str(arg) and basic_b64 not in str(arg) for arg in observed["cmd"])
    assert all(secret not in str(val) for val in observed["env"].values())
    assert observed["env"].get("GIT_CONFIG_COUNT") == "1"
    assert observed["env"].get("GIT_CONFIG_KEY_0") == "http.https://github.com/.extraheader"
    assert len(observed["cred_files_during_exec"]) == 0
    after_creds = set(Path(tempfile.gettempdir()).glob("cognivex_cred_*"))
    assert len(after_creds - before_creds) == 0


def test_sql_multi_schema_nested_procedure_and_qualified_exec_sql(tmp_path):
    """Verify schema-qualified identity, nested CREATE PROCEDURE bodies, CTEs, and non-coincidental EXEC SQL linking."""
    from app.ingestion.sql_parser import parse_sql_ddl_file
    from app.ingestion.sql_ingestor import ingest_parsed_sql
    from app.ingestion.parser_service import parse_cobol_program
    from app.ingestion.graph_ingestor import ingest_parsed_program
    from app.config import get_settings

    ddl_file = tmp_path / "MULTI_SCHEMA.sql"
    ddl_file.write_text(
        """
        CREATE SCHEMA ALPHA;
        CREATE TABLE ALPHA.USERS (
            USER_ID INT PRIMARY KEY,
            ALPHA_CODE VARCHAR(10) NOT NULL
        );

        CREATE SCHEMA BETA;
        CREATE TABLE BETA.USERS (
            USER_ID INT PRIMARY KEY,
            EMAIL VARCHAR(60) NOT NULL
        );
        CREATE TABLE BETA.ORDERS (
            ORDER_ID INT PRIMARY KEY,
            USER_ID INT NOT NULL,
            FOREIGN KEY (USER_ID) REFERENCES ALPHA.USERS (USER_ID)
        );
        CREATE VIEW BETA.V_SUMMARY AS
        WITH RECENT_ORDERS AS (
            SELECT ORDER_ID, USER_ID FROM BETA.ORDERS
        )
        SELECT R.ORDER_ID, U.EMAIL FROM RECENT_ORDERS R JOIN BETA.USERS U ON R.USER_ID = U.USER_ID;

        CREATE PROCEDURE BETA.SP_NESTED_SYNC (IN P_ID INT)
        BEGIN
            IF P_ID > 0 THEN
                SELECT ALPHA_CODE FROM ALPHA.USERS WHERE USER_ID = P_ID;
            END IF;
            CASE P_ID
                WHEN 1 THEN INSERT INTO BETA.USERS (USER_ID, EMAIL) VALUES (P_ID, 'a@b.c');
            END CASE;
            UPDATE BETA.ORDERS SET USER_ID = P_ID WHERE ORDER_ID = 1;
        END;
        """,
        encoding="utf-8",
    )

    parsed_ddl = parse_sql_ddl_file(ddl_file)
    assert parsed_ddl["status"] == "ok"
    assert len(parsed_ddl["tables"]) == 3
    qnames = {t["qualifiedName"] for t in parsed_ddl["tables"]}
    assert qnames == {"ALPHA.USERS", "BETA.USERS", "BETA.ORDERS"}

    # View must resolve BETA.ORDERS & BETA.USERS cleanly and NOT create a fake Table for CTE RECENT_ORDERS
    v_deps = {d["qualifiedName"] for d in parsed_ddl["views"][0]["dependencies"]}
    assert v_deps == {"BETA.ORDERS", "BETA.USERS"}

    # Nested procedure must continue past IF ... END IF and CASE ... END CASE to capture UPDATE BETA.ORDERS
    sp_ops = {(op["operation"], op["qualifiedName"]) for op in parsed_ddl["procedures"][0]["tableOps"]}
    assert ("READS", "ALPHA.USERS") in sp_ops
    assert ("WRITES", "BETA.USERS") in sp_ops
    assert ("WRITES", "BETA.ORDERS") in sp_ops

    ingest_parsed_sql(db_manager, parsed_ddl)

    # Verify both schema-distinct USERS nodes exist with separate columns and cross-schema FK
    users_nodes = db_manager.run_read(
        "MATCH (t:Table {name: 'USERS'}) RETURN t.id AS id, t.schemaName AS schema ORDER BY schema"
    )
    assert [u["id"] for u in users_nodes] == ["table:ALPHA.USERS", "table:BETA.USERS"]

    fk = db_manager.run_read(
        "MATCH (o:Table {id: 'table:BETA.ORDERS'})-[:REFERENCES]->(u:Table) RETURN u.id AS tgt"
    )
    assert fk == [{"tgt": "table:ALPHA.USERS"}]

    # Schema-qualified COBOL EXEC SQL links strictly to BETA.USERS, not ALPHA.USERS
    cbl_qual = tmp_path / "SQLQUAL.cbl"
    cbl_qual.write_text(
        "\n".join([
            "       IDENTIFICATION DIVISION.",
            "       PROGRAM-ID. SQLQUAL.",
            "       DATA DIVISION.",
            "       WORKING-STORAGE SECTION.",
            "       01 WS-E PIC X(20).",
            "       PROCEDURE DIVISION.",
            "       0100-RUN.",
            "           EXEC SQL SELECT EMAIL INTO :WS-E FROM BETA.USERS END-EXEC.",
            "           STOP RUN.",
        ]) + "\n",
        encoding="utf-8",
    )
    settings = get_settings()
    ingest_parsed_program(db_manager, parse_cobol_program(cbl_qual, None, settings))
    qual_targets = db_manager.run_read(
        "MATCH (p:Program {programId: 'SQLQUAL'})-[r:READS]->(t:Table) RETURN t.id AS tid, r.resolutionStatus AS st"
    )
    assert qual_targets == [{"tid": "table:BETA.USERS", "st": "schema_qualified"}]

    # Unqualified EXEC SQL on ambiguous name USERS must NOT falsely attach to ALPHA.USERS or BETA.USERS
    cbl_ambig = tmp_path / "SQLAMBIG.cbl"
    cbl_ambig.write_text(
        "\n".join([
            "       IDENTIFICATION DIVISION.",
            "       PROGRAM-ID. SQLAMBIG.",
            "       PROCEDURE DIVISION.",
            "       0100-RUN.",
            "           EXEC SQL SELECT USER_ID FROM USERS END-EXEC.",
            "           STOP RUN.",
        ]) + "\n",
        encoding="utf-8",
    )
    ingest_parsed_program(db_manager, parse_cobol_program(cbl_ambig, None, settings))
    ambig_targets = db_manager.run_read(
        "MATCH (p:Program {programId: 'SQLAMBIG'})-[r:READS]->(t:Table) RETURN t.id AS tid, r.resolutionStatus AS st"
    )
    assert ambig_targets == [{"tid": "table:AMBIGUOUS.USERS", "st": "ambiguous_unqualified_sql"}]

    # Clean up temporary SQL & COBOL nodes and re-verify clean baseline
    client = authenticated_client(app, role="operator")
    with db_manager.write_session() as s:
        s.run("MATCH (n) DETACH DELETE n")
    seed = client.post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200


def test_banking_schema_column_metadata_and_line_numbers():
    from app.ingestion.sql_parser import parse_sql_ddl_file

    schema_path = SAMPLES_DIR / "BANKING_SCHEMA.sql"
    parsed = parse_sql_ddl_file(schema_path)
    cols_by_key = {
        (c["qualifiedTable"], c["name"]): c
        for tbl in parsed["tables"]
        for c in tbl.get("columns", [])
    }

    expected_parser = {
        ("BANKING_CORE.ACCOUNT_MASTER", "ACCT_ID"): ("VARCHAR(12)", False, True, 13),
        ("BANKING_CORE.LOAN_LEDGER", "LOAN_ID"): ("VARCHAR(12)", False, True, 21),
        ("BANKING_CORE.LOAN_LEDGER", "ACCT_ID"): ("VARCHAR(12)", False, False, 22),
        ("BANKING_CORE.LOAN_LEDGER", "PRINCIPAL"): ("DECIMAL(11,2)", False, False, 23),
        ("BANKING_CORE.LOAN_LEDGER", "EFFECTIVE_RATE"): ("DECIMAL(6,4)", False, False, 24),
        ("BANKING_CORE.LOAN_LEDGER", "APPROVAL_STATUS"): ("CHAR(1)", False, False, 25),
    }
    for key, (dtype, nullable, is_pk, line_no) in expected_parser.items():
        col = cols_by_key[key]
        assert col["dataType"] == dtype
        assert col["nullable"] is nullable
        assert col["isPrimaryKey"] is is_pk
        assert col["startLine"] == line_no
        assert col["endLine"] == line_no
        assert col["sourceFile"] == "BANKING_SCHEMA.sql"
        assert key[1] in col.get("snippet", "")

    # Verify Neo4j persistence + API /api/graph/node/{id} details for every checked column
    client = authenticated_client(app, role="operator")
    seed = client.post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200

    for (qtable, cname), (dtype, nullable, is_pk, line_no) in expected_parser.items():
        col_id = f"col:{qtable}:{cname}"
        res = client.get(f"/api/graph/node/{col_id}")
        assert res.status_code == 200, f"Missing node {col_id}"
        payload = res.json()
        props = payload["node"]["properties"]
        assert props["dataType"] == dtype
        assert props["nullable"] is nullable
        assert props["isPrimaryKey"] is is_pk
        assert props["qualifiedTable"] == qtable
        assert props["sourceFile"] == "BANKING_SCHEMA.sql"
        assert props["startLine"] == line_no
        assert props["endLine"] == line_no
        snippet_lines = payload["sourceSnippet"]["lines"]
        assert any(sline["line"] == line_no and cname in sline["text"] for sline in snippet_lines)
