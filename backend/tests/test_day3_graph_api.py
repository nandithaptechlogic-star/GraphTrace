"""Day 3 verification tests: bounded graph queries, abstraction levels, search, expand, and provenance."""

from app.main import app
from tests.auth_helper import authenticated_client


client = authenticated_client(app, role="viewer")


def test_graph_stats_and_all_abstraction_levels():
    stats = client.get("/api/graph/stats")
    assert stats.status_code == 200
    sdata = stats.json()
    assert sdata["isEmpty"] is False
    assert sdata["nodesByType"]["Program"] == 5

    for lvl in ["enterprise", "system", "program", "section", "paragraph", "variable"]:
        resp = client.get(f"/api/graph/overview?level={lvl}&limit=80")
        assert resp.status_code == 200
        body = resp.json()
        assert body["level"] == lvl
        assert len(body["nodes"]) > 0
        assert len(body["nodes"]) <= 80

    bad_lvl = client.get("/api/graph/overview?level=unknown")
    assert bad_lvl.status_code == 400


def test_search_expand_and_node_details_with_source_snippet():
    sr = client.get("/api/graph/search?q=RATECALC&node_types=Program")
    assert sr.status_code == 200
    results = sr.json()["results"]
    assert any(n["id"] == "prog:DEFAULT:RATECALC" for n in results)

    exp = client.get("/api/graph/expand/prog:DEFAULT:RATECALC?limit=30")
    assert exp.status_code == 200
    ebody = exp.json()
    assert any(n["id"] == "prog:DEFAULT:RATECALC" for n in ebody["nodes"])
    assert len(ebody["edges"]) > 0

    det = client.get("/api/graph/node/prog:DEFAULT:RATECALC")
    assert det.status_code == 200
    dbody = det.json()
    assert dbody["node"]["properties"]["sourceFile"] == "RATECALC.cbl"
    assert len(dbody["outgoing"]) > 0

    # Backward-compatible lookup by legacy un-scoped ID works when unambiguous
    det_legacy = client.get("/api/graph/node/prog:RATECALC")
    assert det_legacy.status_code == 200
    assert det_legacy.json()["node"]["id"] == "prog:DEFAULT:RATECALC"

    # Check a BusinessRule node carries source snippet lines
    rule_search = client.get("/api/graph/search?q=SCORE&node_types=BusinessRule").json()["results"]
    assert len(rule_search) > 0
    rule_det = client.get(f"/api/graph/node/{rule_search[0]['id']}").json()
    assert rule_det["sourceSnippet"] is not None
    assert rule_det["sourceSnippet"]["file"] == "RATECALC.cbl"

    missing = client.get("/api/graph/node/prog:DOES_NOT_EXIST")
    assert missing.status_code == 404

    admin_client = authenticated_client(app, role="admin")
    conn = admin_client.get("/api/graph/connection")
    assert conn.status_code == 200
    cdata = conn.json()
    assert cdata["connected"] is True
    assert cdata["readAccessMode"] == "READ_ACCESS"
    assert cdata["constraintsCount"] >= 8


def test_stage3_server_clusters_and_system_filter():
    # Ensure baseline samples are loaded cleanly
    op_client = authenticated_client(app, role="operator")
    seed = op_client.post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200

    grp_sys = client.get("/api/graph/groups?group_by=system&limit=50")
    assert grp_sys.status_code == 200
    gbody = grp_sys.json()
    assert gbody["groupBy"] == "system"
    keys = {g["key"] for g in gbody["groups"]}
    assert "LOAN-ORIGINATION" in keys
    assert "BATCH-SETTLEMENT" in keys
    assert len(gbody["clusterSubgraph"]["nodes"]) >= 3

    ov_sys = client.get("/api/graph/overview?level=program&system_id=LOAN-ORIGINATION&limit=50")
    assert ov_sys.status_code == 200
    ov_nodes = ov_sys.json()["nodes"]
    prog_labels = {n["label"] for n in ov_nodes if n["nodeType"] == "Program"}
    assert "ACCTMGR" in prog_labels
    assert "RATECALC" in prog_labels
    assert "RPTGEN" not in prog_labels
    # Verify systemName propagated to child entities (Paragraph/Section/Variable) for Group by System
    ov_para = client.get("/api/graph/overview?level=paragraph&system_id=LOAN-ORIGINATION&limit=50")
    assert ov_para.status_code == 200
    assert any(
        n["properties"].get("systemName") == "LOAN-ORIGINATION"
        for n in ov_para.json()["nodes"]
        if n["nodeType"] == "Paragraph"
    )

    bad_grp = client.get("/api/graph/groups?group_by=invalid")
    assert bad_grp.status_code == 400
