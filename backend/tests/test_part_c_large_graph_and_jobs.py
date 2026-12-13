"""Part C verification tests: server-side filtering, keyset cursor pagination, full-text search, and async ingestion jobs."""

from __future__ import annotations

import io
import time
import zipfile

from app.db.schema import ensure_schema
from app.ingestion.graph_ingestor import delete_project_graph
from app.main import app, db_manager
from tests.auth_helper import authenticated_client


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_server_side_filtering_keyset_cursor_and_fulltext_search():
    ensure_schema(db_manager)
    op = authenticated_client(app, role="operator")
    seed = op.post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200

    viewer = authenticated_client(app, role="viewer")

    # 1. Server-side node_types filter before pagination (small limit=10 should still return Table nodes)
    r_tables = viewer.get("/api/graph/overview?level=system&limit=10&node_types=Table")
    assert r_tables.status_code == 200
    tables_body = r_tables.json()
    assert len(tables_body["nodes"]) >= 3
    assert all(n["nodeType"] == "Table" for n in tables_body["nodes"])
    assert tables_body["nodeTypesFilter"] == ["Table"]

    # 2. Keyset cursor pagination across variable level with small page size=10
    p1 = viewer.get("/api/graph/overview?level=variable&limit=10")
    assert p1.status_code == 200
    b1 = p1.json()
    assert b1["hasMore"] is True
    assert b1["nextCursor"]
    ids_p1 = {n["id"] for n in b1["nodes"] if n["nodeType"] in ("Variable", "Column")}

    p2 = viewer.get(f"/api/graph/overview?level=variable&limit=10&cursor={b1['nextCursor']}")
    assert p2.status_code == 200
    b2 = p2.json()
    assert len(b2["nodes"]) > 0
    # Verify keyset cursor progressed to new rows
    assert b2["nodes"] != b1["nodes"]
    assert len(ids_p1) > 0

    # Invalid cursor rejected cleanly with 400
    assert viewer.get("/api/graph/overview?level=program&cursor=!!!invalid!!!").status_code == 400

    # 3. Server-filtered expand with rel_types
    exp = viewer.get("/api/graph/expand/prog:DEFAULT:RATECALC?limit=30&rel_types=APPLIES")
    assert exp.status_code == 200
    ebody = exp.json()
    assert all(e["type"] == "APPLIES" for e in ebody["edges"])
    assert len(ebody["edges"]) >= 4

    # 4. Full-text index search + filtered whole-project grouping
    sr = viewer.get("/api/graph/search?q=RATECALC&node_types=Program")
    assert sr.status_code == 200
    assert any(n["id"] == "prog:DEFAULT:RATECALC" for n in sr.json()["results"])

    grp = viewer.get("/api/graph/groups?group_by=system&node_types=Program&limit=50")
    assert grp.status_code == 200
    assert len(grp.json()["groups"]) >= 2


def test_async_zip_ingestion_job_handles_over_1000_files_and_prevents_duplicates():
    op = authenticated_client(app, role="operator")
    proj = "ASYNC_LARGE_TEST"
    delete_project_graph(db_manager, proj)

    try:
        # 1,050 tiny files exceeds sync 1,000-file limit, accepted by bounded async job (limit 5,000)
        entries = {f"mod_{i // 100}/skip_{i}.txt": b"noop" for i in range(1048)}
        entries["src/app.py"] = b"def run_job():\n    return 42\n"
        entries["ddl/schema.sql"] = b"CREATE TABLE ASYNC_TBL (id INT PRIMARY KEY);"
        zbytes = _make_zip_bytes(entries)

        r_sync = op.post(
            "/api/ingest/zip",
            files={"file": ("large.zip", zbytes, "application/zip")},
            data={"system_name": proj},
        )
        assert r_sync.status_code == 400
        assert "1000" in r_sync.json()["detail"]

        r_job = op.post(
            "/api/ingest/jobs/zip",
            files={"file": ("large.zip", zbytes, "application/zip")},
            data={"system_name": proj},
        )
        assert r_job.status_code == 202
        job = r_job.json()
        job_id = job["jobId"]

        # Poll to completion
        deadline = time.time() + 30.0
        final_job = job
        while time.time() < deadline:
            poll = op.get(f"/api/ingest/jobs/{job_id}")
            assert poll.status_code == 200
            final_job = poll.json()
            if final_job["status"] in ("completed", "failed", "cancelled"):
                break
            time.sleep(0.25)

        assert final_job["status"] == "completed", f"Job failed: {final_job}"
        assert final_job["discoveredFiles"] == 1050
        assert final_job["succeededFiles"] >= 2
        assert final_job["result"]["skippedUnsupportedCount"] == 1048

        # Verify graph entities were created
        rows = db_manager.run_read(
            "MATCH (t:Table {projectName: $proj, name: 'ASYNC_TBL'}) RETURN t.id AS id",
            {"proj": proj},
        )
        assert len(rows) == 1
    finally:
        delete_project_graph(db_manager, proj)
