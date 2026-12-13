"""Day 5 verification tests: upstream/downstream dependency and impact analysis."""

from app.main import app, db_manager
from tests.auth_helper import authenticated_client


client = authenticated_client(app, role="viewer")


def test_upstream_and_downstream_impact_for_ratecalc():
    resp = client.get("/api/impact/prog:DEFAULT:RATECALC?direction=both&max_depth=4")
    assert resp.status_code == 200
    data = resp.json()

    assert data["target"]["id"] == "prog:DEFAULT:RATECALC"
    assert "does not prove a runtime failure" in data["disclaimer"]

    up_map = {item["node"]["id"]: item for item in data["upstream"]}
    down_map = {item["node"]["id"]: item for item in data["downstream"]}

    # ACCTMGR directly calls RATECALC (distance 1); BATCHSET calls ACCTMGR (distance 2 indirect)
    assert up_map["prog:DEFAULT:ACCTMGR"]["impactKind"] == "direct"
    assert up_map["prog:DEFAULT:ACCTMGR"]["distance"] == 1
    assert up_map["prog:DEFAULT:BATCHSET"]["impactKind"] == "indirect"
    assert up_map["prog:DEFAULT:BATCHSET"]["distance"] >= 2

    # RATECALC directly calls AUDITLOG and applies business rules
    assert down_map["prog:DEFAULT:AUDITLOG"]["impactKind"] == "direct"
    assert any(item["node"]["nodeType"] == "BusinessRule" for item in data["downstream"])


def test_multiple_paths_and_deduplication_to_auditlog():
    # BATCHSET reaches AUDITLOG via ACCTMGR, RPTGEN, and ACCTMGR->RATECALC
    resp = client.get("/api/impact/prog:DEFAULT:AUDITLOG?direction=upstream&max_depth=5")
    assert resp.status_code == 200
    data = resp.json()

    up_ids = [item["node"]["id"] for item in data["upstream"]]
    # Deduplicated impacted nodes
    assert len(up_ids) == len(set(up_ids))

    batchset_item = next(item for item in data["upstream"] if item["node"]["id"] == "prog:DEFAULT:BATCHSET")
    assert batchset_item["impactKind"] == "indirect"
    assert len(batchset_item["paths"]) >= 2
    assert all(len(p["evidence"]) >= 2 for p in batchset_item["paths"])


def test_cycle_handling_terminates_safely():
    # Temporarily create a controlled cycle between two synthetic Program nodes and clean up afterwards
    with db_manager.write_session() as s:
        s.run(
            """
            MERGE (a:Program {id: 'prog:TMP_CYC_A', name: 'TMP_CYC_A', programId: 'TMP_CYC_A', nodeType: 'Program'})
            MERGE (b:Program {id: 'prog:TMP_CYC_B', name: 'TMP_CYC_B', programId: 'TMP_CYC_B', nodeType: 'Program'})
            MERGE (a)-[:CALLS {sourceFile: 'TMP.cbl', startLine: 10}]->(b)
            MERGE (b)-[:CALLS {sourceFile: 'TMP.cbl', startLine: 20}]->(a)
            """
        )
    try:
        resp = client.get("/api/impact/prog:TMP_CYC_A?direction=downstream&max_depth=5")
        assert resp.status_code == 200
        data = resp.json()
        assert data["cycleDetected"] is True
        down_ids = [item["node"]["id"] for item in data["downstream"]]
        assert down_ids == ["prog:TMP_CYC_B"]
    finally:
        with db_manager.write_session() as s:
            s.run("MATCH (n:Program) WHERE n.id IN ['prog:TMP_CYC_A', 'prog:TMP_CYC_B'] DETACH DELETE n")


def test_impact_missing_entity_returns_404():
    resp = client.get("/api/impact/prog:NONEXISTENT_999")
    assert resp.status_code == 404
