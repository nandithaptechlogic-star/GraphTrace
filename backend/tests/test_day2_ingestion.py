"""Day 2 verification tests: COBOL parsing, validation, Neo4j ingestion, and idempotency."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app, db_manager
from app.ingestion.parser_service import parse_cobol_program

SAMPLES_DIR = Path(__file__).resolve().parent.parent.parent / "samples"
EDGE_DIR = SAMPLES_DIR / "edge_cases"


def _graph_counts():
    nodes = db_manager.run_read("MATCH (n) RETURN count(n) AS c")[0]["c"]
    rels = db_manager.run_read("MATCH ()-[r]->() RETURN count(r) AS c")[0]["c"]
    return nodes, rels


def test_parse_valid_and_edge_case_cobol():
    settings = get_settings()

    acct = parse_cobol_program(SAMPLES_DIR / "ACCTMGR.cbl", SAMPLES_DIR, settings)
    assert acct["status"] == "ok"
    assert acct["programId"] == "ACCTMGR"
    assert acct["author"] == "COGNIVEX-SAMPLES"
    assert any(c["targetProgram"] == "RATECALC" for c in acct["calls"])
    assert any(c["targetProgram"] == "AUDITLOG" for c in acct["calls"])
    assert any(op["operation"] == "WRITES" and op["file"] == "LOAN-LEDGER-FILE" for op in acct["fileOps"])

    bad = parse_cobol_program(EDGE_DIR / "MALFORMED.cbl", SAMPLES_DIR, settings)
    assert bad["status"] == "error"
    assert "syntax error" in bad["error"].lower()

    sql_prog = parse_cobol_program(EDGE_DIR / "SQLDIALECT.cbl", SAMPLES_DIR, settings)
    assert sql_prog["status"] == "ok"
    assert len(sql_prog["unsupportedConstructs"]) >= 1


def test_ingest_samples_and_idempotency():
    # Clean slate for deterministic count check
    with db_manager.write_session() as s:
        s.run("MATCH (n) DETACH DELETE n")

    client = TestClient(app)
    r1 = client.post("/api/ingest/samples")
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["processed"] == 5
    assert body1["succeeded"] == 5
    assert body1["failed"] == 0

    nodes_1, rels_1 = _graph_counts()
    assert nodes_1 > 50
    assert rels_1 > 50

    # Second ingestion must not duplicate nodes or relationships
    r2 = client.post("/api/ingest/samples")
    assert r2.status_code == 200
    nodes_2, rels_2 = _graph_counts()
    assert nodes_2 == nodes_1
    assert rels_2 == rels_1


def test_verified_cross_program_relationships_and_provenance():
    calls = db_manager.run_read(
        """
        MATCH (a:Program {programId: 'ACCTMGR'})-[r:CALLS]->(b:Program {programId: 'RATECALC'})
        RETURN r.sourceFile AS src, r.startLine AS line, r.viaParagraph AS para
        """
    )
    assert len(calls) == 1
    assert calls[0]["src"] == "ACCTMGR.cbl"
    assert calls[0]["para"] == "0310-PREPARE-REQUEST"
    assert calls[0]["line"] is not None

    # Shared physical file LOANLEDG.DAT bridges ACCTMGR (WRITES) and RPTGEN (READS)
    shared = db_manager.run_read(
        """
        MATCH (w:Program)-[:WRITES]->(f:File {id: 'file:LOANLEDG.DAT'})<-[:READS]-(r:Program)
        RETURN w.programId AS writer, r.programId AS reader
        """
    )
    assert {"writer": "ACCTMGR", "reader": "RPTGEN"} in shared

    rules = db_manager.run_read(
        """
        MATCH (p:Program {programId: 'RATECALC'})-[:APPLIES]->(br:BusinessRule)
        RETURN br.kind AS kind, br.condition AS cond, br.sourceFile AS src, br.startLine AS line
        """
    )
    assert len(rules) == 6
    assert all(r["src"] == "RATECALC.cbl" and r["line"] for r in rules)


def test_upload_rejects_malformed_and_invalid_extension():
    client = TestClient(app)
    resp = client.post(
        "/api/ingest/files",
        files=[("files", ("bad.txt", b"not cobol", "text/plain"))],
    )
    assert resp.status_code == 200
    res = resp.json()["results"][0]
    assert res["status"] == "error"
    assert "Unsupported file extension" in res["error"]

    malformed_bytes = (EDGE_DIR / "MALFORMED.cbl").read_bytes()
    resp2 = client.post(
        "/api/ingest/files",
        files=[("files", ("MALFORMED.cbl", malformed_bytes, "text/plain"))],
    )
    assert resp2.status_code == 200
    res2 = resp2.json()["results"][0]
    assert res2["status"] == "error"
    assert "syntax error" in res2["error"].lower()
