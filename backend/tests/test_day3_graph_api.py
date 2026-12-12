"""Day 3 verification tests: bounded graph queries, abstraction levels, search, expand, and provenance."""

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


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
    assert any(n["id"] == "prog:RATECALC" for n in results)

    exp = client.get("/api/graph/expand/prog:RATECALC?limit=30")
    assert exp.status_code == 200
    ebody = exp.json()
    assert any(n["id"] == "prog:RATECALC" for n in ebody["nodes"])
    assert len(ebody["edges"]) > 0

    det = client.get("/api/graph/node/prog:RATECALC")
    assert det.status_code == 200
    dbody = det.json()
    assert dbody["node"]["properties"]["sourceFile"] == "RATECALC.cbl"
    assert len(dbody["outgoing"]) > 0

    # Check a BusinessRule node carries source snippet lines
    rule_search = client.get("/api/graph/search?q=SCORE&node_types=BusinessRule").json()["results"]
    assert len(rule_search) > 0
    rule_det = client.get(f"/api/graph/node/{rule_search[0]['id']}").json()
    assert rule_det["sourceSnippet"] is not None
    assert rule_det["sourceSnippet"]["file"] == "RATECALC.cbl"

    missing = client.get("/api/graph/node/prog:DOES_NOT_EXIST")
    assert missing.status_code == 404

    conn = client.get("/api/graph/connection")
    assert conn.status_code == 200
    cdata = conn.json()
    assert cdata["connected"] is True
    assert cdata["readAccessMode"] == "READ_ACCESS"
    assert cdata["constraintsCount"] >= 8
