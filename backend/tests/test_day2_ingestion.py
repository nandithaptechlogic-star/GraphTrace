"""Day 2 verification tests: COBOL parsing, validation, Neo4j ingestion, and idempotency."""

from pathlib import Path
from app.config import get_settings
from app.main import app, db_manager
from app.ingestion.parser_service import parse_cobol_program
from tests.auth_helper import authenticated_client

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

    client = authenticated_client(app, role="operator")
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

    # Shared physical file LOANLEDG.DAT bridges ACCTMGR (WRITES) and RPTGEN (READS) inside DEFAULT project
    shared = db_manager.run_read(
        """
        MATCH (w:Program)-[:WRITES]->(f:File {id: 'file:DEFAULT:LOANLEDG.DAT'})<-[:READS]-(r:Program)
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
    client = authenticated_client(app, role="operator")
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


def test_cobol_semantic_provenance_conditions_dynamic_call_and_perform_thru(tmp_path):
    """Verify nested copybook line mapping, whitespace-preserved rules, dynamic CALL, and PERFORM THRU range."""
    # 1. Original vs expanded provenance on ACCTMGR.cbl (after two COPY statements)
    calls = db_manager.run_read(
        """
        MATCH (a:Program {programId: 'ACCTMGR'})-[r:CALLS]->(b:Program {programId: 'AUDITLOG'})
        RETURN r.sourceFile AS src, r.startLine AS origLine, r.expandedStartLine AS expLine, r.provenanceStatus AS pstat
        """
    )
    assert calls[0]["src"] == "ACCTMGR.cbl"
    assert calls[0]["origLine"] == 62  # Exact raw line in ACCTMGR.cbl (before fix was shifted to 107)
    assert calls[0]["expLine"] == 107
    assert calls[0]["pstat"] == "exact"

    # Business rules preserve whitespace/operators verbatim from token stream
    rules = db_manager.run_read(
        "MATCH (p:Program {programId: 'RATECALC'})-[:APPLIES]->(br:BusinessRule) RETURN br.condition AS cond"
    )
    conds = {r["cond"] for r in rules}
    assert "SEG-PREMIUM OR SEG-CORPORATE" in conds
    assert "ACCT-FROZEN OR ACCT-CLOSED" in conds

    # 2. Nested copybooks + dynamic CALL + PERFORM A THRU C with intermediate paragraph B + COPY REPLACING
    cb_dir = tmp_path / "cbs"
    cb_dir.mkdir()
    (cb_dir / "INNERCPY.cpy").write_text(
        "       05  INNER-VAL PIC X(08) VALUE 'TARGETP'.\n",
        encoding="utf-8",
    )
    (cb_dir / "OUTERCPY.cpy").write_text(
        "       01  OUTER-REC.\n           COPY INNERCPY.\n       05  OUTER-FLAG PIC X.\n",
        encoding="utf-8",
    )
    (cb_dir / "REPLCPY.cpy").write_text(
        "       01  :PREFIX:-CODE PIC X(02).\n",
        encoding="utf-8",
    )
    prog_file = tmp_path / "SEMPROG.cbl"
    prog_file.write_text(
        "\n".join([
            "       IDENTIFICATION DIVISION.",                  # 1
            "       PROGRAM-ID. SEMPROG.",                     # 2
            "       DATA DIVISION.",                           # 3
            "       WORKING-STORAGE SECTION.",                 # 4
            "       01  PRE-COPY-VAR PIC X VALUE 'A'.",        # 5
            "           COPY OUTERCPY.",                       # 6 (expands 1 + 1 + 1 = 3 lines -> +2 shift)
            "           COPY REPLCPY REPLACING ==:PREFIX:== BY ==WS==.",  # 7
            "       01  POST-COPY-VAR PIC X VALUE 'B'.",       # 8
            "       PROCEDURE DIVISION.",                      # 9
            "       0100-START.",                              # 10
            "           PERFORM 0200-FIRST THRU 0400-LAST.",   # 11
            "           CALL INNER-VAL.",                      # 12 (dynamic call -> NOT static Program)
            "           CALL 'REALPGM'.",                      # 13 (static call)
            "           STOP RUN.",                            # 14
            "       0200-FIRST.",                              # 15
            "           MOVE 'X' TO PRE-COPY-VAR.",            # 16
            "       0300-MIDDLE.",                             # 17 (intervening fall-through paragraph!)
            "           MOVE 'Y' TO POST-COPY-VAR.",           # 18
            "       0400-LAST.",                               # 19
            "           EXIT.",                                # 20
        ]) + "\n",
        encoding="utf-8",
    )

    from app.ingestion.graph_ingestor import ingest_parsed_program

    parsed = parse_cobol_program(prog_file, cb_dir, get_settings())
    assert parsed["status"] == "ok"

    vars_by_name = {v["name"]: v for v in parsed["variables"]}
    assert vars_by_name["PRE-COPY-VAR"]["startLine"] == 5
    assert vars_by_name["INNER-VAL"]["sourceFile"] == "INNERCPY.cpy"
    assert vars_by_name["INNER-VAL"]["startLine"] == 1
    assert vars_by_name["OUTER-FLAG"]["sourceFile"] == "OUTERCPY.cpy"
    assert vars_by_name["OUTER-FLAG"]["startLine"] == 3
    assert vars_by_name["POST-COPY-VAR"]["startLine"] == 8
    # COPY REPLACING altered text: must not report a guessed wrong line
    assert vars_by_name["WS-CODE"]["provenanceStatus"] == "unavailable"
    assert vars_by_name["WS-CODE"]["startLine"] is None

    # Ingest SEMPROG and verify Neo4j semantics
    ing = ingest_parsed_program(db_manager, parsed, explicit_system="TEST-SEM")
    assert ing["status"] == "ok"

    # Dynamic call creates DynamicCallTarget + DYNAMIC_CALLS (NOT a static Program node!)
    fake_prog = db_manager.run_read("MATCH (p:Program {programId: 'INNER-VAL'}) RETURN p")
    assert fake_prog == []
    dyn = db_manager.run_read(
        """
        MATCH (p:Program {programId: 'SEMPROG'})-[r:DYNAMIC_CALLS]->(d:DynamicCallTarget {name: 'INNER-VAL'})
        OPTIONAL MATCH (d)-[:USES]->(v:Variable {name: 'INNER-VAL'})
        RETURN r.startLine AS line, r.resolutionStatus AS status, v.name AS varName
        """
    )
    assert len(dyn) == 1
    assert dyn[0]["line"] == 12
    assert dyn[0]["status"] == "dynamic_unresolved"
    assert dyn[0]["varName"] == "INNER-VAL"

    # PERFORM 0200-FIRST THRU 0400-LAST includes intervening 0300-MIDDLE!
    perfs = db_manager.run_read(
        """
        MATCH (a:Paragraph {programId: 'SEMPROG', name: '0100-START'})-[r:PERFORMS]->(b:Paragraph)
        RETURN b.name AS tgt, r.performKind AS kind, r.isRangeEndpoint AS endpoint, r.startLine AS line
        ORDER BY tgt
        """
    )
    by_tgt = {r["tgt"]: r for r in perfs}
    assert set(by_tgt.keys()) == {"0200-FIRST", "0300-MIDDLE", "0400-LAST"}
    assert by_tgt["0300-MIDDLE"]["kind"] == "thru_range"
    assert by_tgt["0300-MIDDLE"]["endpoint"] is False
    assert by_tgt["0200-FIRST"]["line"] == 11

    # Clean up SEMPROG test data from live Neo4j
    with db_manager.write_session() as s:
        s.run("MATCH (n {projectName: 'TEST-SEM'}) DETACH DELETE n")
        s.run("MATCH (p:Program {id: 'prog:TEST-SEM:REALPGM'}) DETACH DELETE p")
