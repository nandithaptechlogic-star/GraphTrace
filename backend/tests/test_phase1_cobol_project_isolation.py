"""Phase 1 regression tests: strict project-scoped COBOL IDs, cleanup, and EXEC SQL isolation."""

from __future__ import annotations

import io
import zipfile

from app.ingestion.graph_ingestor import delete_project_graph, migrate_legacy_cobol_nodes
from app.main import app, db_manager
from tests.auth_helper import authenticated_client


def _make_zip_bytes(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, text in entries.items():
            zf.writestr(name, text.encode("utf-8"))
    return buf.getvalue()


def _project_payload(limit_amt: str, table_col: str, extra_rule: bool = False) -> bytes:
    cpy = "\n".join(
        [
            "       01  SHARED-REC.",
            "           05  REC-ID    PIC X(08).",
            "           05  REC-AMT   PIC 9(06).",
        ]
    ) + "\n"
    sql = "\n".join(
        [
            f"CREATE TABLE LEDGER_TBL (REC_ID VARCHAR(8) PRIMARY KEY, {table_col} INT NOT NULL);",
        ]
    ) + "\n"
    extra_lines = ["           IF REC-AMT > 999 THEN", "               DISPLAY 'HIGH'", "           END-IF"] if extra_rule else []
    cbl = "\n".join(
        [
            "       IDENTIFICATION DIVISION.",
            "       PROGRAM-ID. DUPPROG.",
            "       ENVIRONMENT DIVISION.",
            "       INPUT-OUTPUT SECTION.",
            "       FILE-CONTROL.",
            "           SELECT COMMON-FILE ASSIGN TO 'COMMON.DAT'.",
            "       DATA DIVISION.",
            "       FILE SECTION.",
            "       FD  COMMON-FILE.",
            "       01  COMMON-REC PIC X(40).",
            "       WORKING-STORAGE SECTION.",
            "           COPY SHAREDCPY.",
            "       01  WS-DYN-TARGET PIC X(08) VALUE 'HELPER'.",
            "       PROCEDURE DIVISION.",
            "       MAIN-SEC SECTION.",
            "       0100-START.",
            "           OPEN INPUT COMMON-FILE.",
            "           READ COMMON-FILE.",
            "           PERFORM 0200-FIRST THRU 0400-LAST.",
            f"           IF REC-AMT > {limit_amt} THEN",
            "               CALL 'SUBPROG'",
            "           END-IF.",
            "           CALL WS-DYN-TARGET.",
            "           EXEC SQL SELECT REC_ID FROM LEDGER_TBL END-EXEC.",
            *extra_lines,
            "           STOP RUN.",
            "       0200-FIRST.",
            "           MOVE 'A1' TO REC-ID.",
            "       0300-MIDDLE.",
            "           MOVE 100 TO REC-AMT.",
            "       0400-LAST.",
            "           EXIT.",
        ]
    ) + "\n"
    return _make_zip_bytes(
        {
            "src/SHAREDCPY.cpy": cpy,
            "ddl/LEDGER.sql": sql,
            "src/DUPPROG.cbl": cbl,
        }
    )


def test_multi_project_cobol_isolation_reingest_and_delete():
    client = authenticated_client(app, role="operator")
    p1 = "PHASE1_COBOL_A"
    p2 = "PHASE1_COBOL_B"

    delete_project_graph(db_manager, p1)
    delete_project_graph(db_manager, p2)
    try:
        r1 = client.post(
            "/api/ingest/zip",
            files={"file": ("proj_a.zip", _project_payload("500", "A_FLAG"), "application/zip")},
            data={"system_name": p1},
        )
        assert r1.status_code == 200
        assert r1.json()["succeeded"] == 2

        r2 = client.post(
            "/api/ingest/zip",
            files={"file": ("proj_b.zip", _project_payload("750", "B_FLAG"), "application/zip")},
            data={"system_name": p2},
        )
        assert r2.status_code == 200
        assert r2.json()["succeeded"] == 2

        # Every COBOL entity type must exist distinctly in both project namespaces
        for label, expected_count in (
            ("Program", 2),  # DUPPROG + referenced SUBPROG per project -> 4 total across both, check DUPPROG specifically
            ("Section", 2),
            ("Paragraph", 8),
            ("Variable", 10),
            ("Copybook", 2),
            ("File", 2),
            ("BusinessRule", 2),
            ("DynamicCallTarget", 2),
            ("Table", 2),
        ):
            rows = db_manager.run_read(
                f"MATCH (n:{label}) WHERE n.projectName IN [$p1, $p2] RETURN n.id AS id, n.projectName AS proj ORDER BY id",
                {"p1": p1, "p2": p2},
            )
            if label == "Program":
                dup_rows = [r for r in rows if r["id"].endswith(":DUPPROG")]
                assert {r["id"] for r in dup_rows} == {f"prog:{p1}:DUPPROG", f"prog:{p2}:DUPPROG"}
            else:
                assert len(rows) == expected_count, f"Unexpected count for {label}: {rows}"
                assert all(f":{r['proj']}:" in r["id"] for r in rows)

        # Zero cross-project edges between PHASE1_COBOL_A and PHASE1_COBOL_B (or DEFAULT)
        cross = db_manager.run_read(
            """
            MATCH (a)-[r]->(b)
            WHERE a.projectName IN [$p1, $p2]
              AND coalesce(b.projectName, 'UNSET') <> a.projectName
            RETURN count(r) AS cnt
            """,
            {"p1": p1, "p2": p2},
        )[0]["cnt"]
        assert cross == 0

        # Verify EXEC SQL links stay strictly within originating project's LEDGER_TBL
        sql_links_a = db_manager.run_read(
            "MATCH (p:Program {id: $pid})-[r:READS]->(t:Table) RETURN t.id AS tid, t.projectName AS tproj",
            {"pid": f"prog:{p1}:DUPPROG"},
        )
        sql_links_b = db_manager.run_read(
            "MATCH (p:Program {id: $pid})-[r:READS]->(t:Table) RETURN t.id AS tid, t.projectName AS tproj",
            {"pid": f"prog:{p2}:DUPPROG"},
        )
        assert sql_links_a == [{"tid": f"table:{p1}:DEFAULT.LEDGER_TBL", "tproj": p1}]
        assert sql_links_b == [{"tid": f"table:{p2}:DEFAULT.LEDGER_TBL", "tproj": p2}]

        # Verify COBOL semantics preserved inside both projects (nested section para, PERFORM THRU middle, rule whitespace)
        perfs_a = db_manager.run_read(
            "MATCH (:Paragraph {id: $src})-[r:PERFORMS]->(dst:Paragraph) RETURN dst.name AS tgt, r.isRangeEndpoint AS ep",
            {"src": f"para:{p1}:DUPPROG:0100-START"},
        )
        assert any(row["tgt"] == "0300-MIDDLE" and row["ep"] is False for row in perfs_a)

        # Un-scoped legacy lookup must NOT guess across two colliding projects
        assert client.get("/api/graph/node/prog:DUPPROG").status_code == 404
        assert client.get(f"/api/graph/node/prog:{p1}:DUPPROG").status_code == 200
        assert client.get(f"/api/graph/node/prog:{p2}:DUPPROG").status_code == 200

        stats_b_before = client.get(f"/api/graph/stats?project={p2}").json()

        # Re-ingest Project A with an additional rule -> Project B remains 100% untouched
        r1_re = client.post(
            "/api/ingest/zip",
            files={"file": ("proj_a.zip", _project_payload("500", "A_FLAG", extra_rule=True), "application/zip")},
            data={"system_name": p1},
        )
        assert r1_re.status_code == 200
        stats_a_after = client.get(f"/api/graph/stats?project={p1}").json()
        stats_b_after = client.get(f"/api/graph/stats?project={p2}").json()
        assert stats_a_after["nodesByType"]["BusinessRule"] == 2
        assert stats_b_after == stats_b_before

        # Delete Project A via DELETE /api/ingest/project/{name} -> Project B stays completely intact
        del_resp = client.delete(f"/api/ingest/project/{p1}")
        assert del_resp.status_code == 200
        assert del_resp.json()["deletedNodes"] > 0

        assert client.get(f"/api/graph/stats?project={p1}").json()["totalNodes"] == 0
        assert client.get(f"/api/graph/stats?project={p2}").json() == stats_b_before

        # Confirm Project B's Copybook, File, Table, and Rules survived untouched
        survived_b = db_manager.run_read(
            """
            MATCH (p:Program {id: $pid})
            OPTIONAL MATCH (p)-[:INCLUDES]->(c:Copybook)
            OPTIONAL MATCH (p)-[:READS]->(f:File)
            OPTIONAL MATCH (p)-[:READS]->(t:Table)
            OPTIONAL MATCH (p)-[:APPLIES]->(r:BusinessRule)
            RETURN count(DISTINCT c) AS cbs, count(DISTINCT f) AS files, count(DISTINCT t) AS tbls, count(DISTINCT r) AS rules
            """,
            {"pid": f"prog:{p2}:DUPPROG"},
        )[0]
        assert survived_b == {"cbs": 1, "files": 1, "tbls": 1, "rules": 1}
    finally:
        delete_project_graph(db_manager, p1)
        delete_project_graph(db_manager, p2)


def test_legacy_cobol_id_migration_is_idempotent():
    with db_manager.write_session() as s:
        s.run(
            """
            MERGE (p:Program {id: 'prog:LEGTEST'})
            SET p.name = 'LEGTEST', p.programId = 'LEGTEST', p.nodeType = 'Program'
            REMOVE p.projectName
            MERGE (c:Copybook {id: 'copybook:LEGCPY'})
            SET c.name = 'LEGCPY', c.nodeType = 'Copybook'
            REMOVE c.projectName
            MERGE (f:File {id: 'file:LEGDATA.DAT'})
            SET f.name = 'LEGDATA.DAT', f.nodeType = 'File'
            REMOVE f.projectName
            MERGE (p)-[:INCLUDES]->(c)
            MERGE (p)-[:READS]->(f)
            """
        )
    try:
        res = migrate_legacy_cobol_nodes(db_manager, target_project="DEFAULT")
        assert res["migrated"] >= 3
        migrated = db_manager.run_read(
            """
            MATCH (p:Program {id: 'prog:DEFAULT:LEGTEST'})-[:INCLUDES]->(c:Copybook {id: 'copybook:DEFAULT:LEGCPY'}),
                  (p)-[:READS]->(f:File {id: 'file:DEFAULT:LEGDATA.DAT'})
            RETURN p.projectName AS pproj, c.projectName AS cproj, f.projectName AS fproj
            """
        )
        assert migrated == [{"pproj": "DEFAULT", "cproj": "DEFAULT", "fproj": "DEFAULT"}]
        # Running migration twice performs 0 redundant changes
        res2 = migrate_legacy_cobol_nodes(db_manager, target_project="DEFAULT")
        assert res2["migrated"] == 0 and res2["deduplicated"] == 0
    finally:
        with db_manager.write_session() as s:
            s.run(
                "MATCH (n) WHERE n.id IN ['prog:DEFAULT:LEGTEST', 'copybook:DEFAULT:LEGCPY', 'file:DEFAULT:LEGDATA.DAT', 'prog:LEGTEST', 'copybook:LEGCPY', 'file:LEGDATA.DAT'] DETACH DELETE n"
            )
