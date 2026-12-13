"""Day 6 verification tests: security controls, read-only enforcement, concurrency, and failure handling."""

from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.db.neo4j_client import DatabaseUnavailableError, Neo4jManager
from app.main import app, db_manager
from tests.auth_helper import authenticated_client


client = authenticated_client(app, role="admin")


def test_read_session_rejects_write_cypher():
    with pytest.raises(DatabaseUnavailableError):
        db_manager.run_read("CREATE (x:ShouldFail {id: 'blocked'}) RETURN x")


def test_security_headers_and_ingest_key_guard(monkeypatch):
    resp = client.get("/api/graph/stats")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"

    protected = Settings(
        neo4j_uri=get_settings().neo4j_uri,
        neo4j_read_user=get_settings().neo4j_read_user,
        neo4j_read_password=get_settings().neo4j_read_password,
        neo4j_write_user=get_settings().neo4j_write_user,
        neo4j_write_password=get_settings().neo4j_write_password,
        ingest_api_key="secret-test-key",
    )
    app.dependency_overrides[get_settings] = lambda: protected
    try:
        r_unauth = client.post("/api/ingest/samples")
        assert r_unauth.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_disconnected_neo4j_returns_clean_error():
    bad_settings = Settings(
        neo4j_uri="bolt://127.0.0.1:7999",
        neo4j_read_user="neo4j",
        neo4j_read_password="wrong",
        neo4j_write_user="neo4j",
        neo4j_write_password="wrong",
    )
    bad_mgr = Neo4jManager(bad_settings)
    try:
        health = bad_mgr.check_health()
        assert health["connected"] is False
        with pytest.raises(DatabaseUnavailableError):
            bad_mgr.run_read("RETURN 1 AS ok")
    finally:
        bad_mgr.close()


def test_concurrent_graph_requests_and_rate_limit():
    def _hit(_i: int):
        return client.get("/api/graph/overview?level=system&limit=60").status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(_hit, range(12)))
    assert all(c == 200 for c in codes)

    # Verify sliding-window rate limiter on an isolated FastAPI instance with limit=5
    from fastapi import FastAPI
    from app.security import RateLimitAndSecurityMiddleware

    mini = FastAPI()
    mini.add_middleware(RateLimitAndSecurityMiddleware, requests_per_minute=5)

    @mini.get("/api/ping")
    def ping():
        return {"ok": True}

    mc = TestClient(mini)
    statuses = [mc.get("/api/ping").status_code for _ in range(7)]
    assert statuses[:5] == [200] * 5
    assert 429 in statuses[5:]
