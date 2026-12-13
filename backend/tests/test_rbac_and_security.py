"""Comprehensive RBAC, session revocation, password hashing, and least-privilege Neo4j tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
import neo4j
from neo4j.exceptions import Neo4jError
import pytest

from app.auth.service import hash_password, verify_password
from app.config import get_settings
from app.db.neo4j_client import DatabaseUnavailableError
from app.main import app, db_manager
from tests.auth_helper import authenticated_client, login_token


def test_password_hashing_uses_pbkdf2_salt():
    h1 = hash_password("StrongPass!123")
    h2 = hash_password("StrongPass!123")
    assert h1.startswith("pbkdf2_sha256$240000$")
    assert h1 != h2
    assert verify_password("StrongPass!123", h1) is True
    assert verify_password("WrongPass!123", h1) is False


def test_unauthenticated_requests_rejected_while_health_is_public():
    anon = TestClient(app)
    assert anon.get("/api/health").status_code == 200

    protected_gets = [
        "/api/auth/me",
        "/api/graph/stats",
        "/api/graph/overview?level=system",
        "/api/graph/connection",
        "/api/impact/prog:DEFAULT:RATECALC",
        "/api/admin/users",
        "/api/admin/connection",
    ]
    for path in protected_gets:
        r = anon.get(path)
        assert r.status_code == 401, f"Expected 401 for GET {path}, got {r.status_code}"

    assert anon.post("/api/ai/query", json={"question": "Overview?"}).status_code == 401
    assert anon.post("/api/ingest/samples").status_code == 401
    assert anon.delete("/api/ingest/project/DEFAULT").status_code == 401


def test_role_based_access_control_enforced_per_endpoint():
    viewer = authenticated_client(app, role="viewer")
    assert viewer.get("/api/auth/me").json()["user"]["role"] == "viewer"
    assert viewer.get("/api/graph/stats").status_code == 200
    assert viewer.post("/api/ai/query", json={"question": "What does the graph contain?"}).status_code in (200, 503)
    # Viewer must not ingest, delete, or call admin routes
    assert viewer.post("/api/ingest/samples").status_code == 403
    assert viewer.delete("/api/ingest/project/NONEXISTENT_TEST").status_code == 403
    assert viewer.get("/api/admin/users").status_code == 403
    assert viewer.get("/api/graph/connection").status_code == 403

    operator = authenticated_client(app, role="operator")
    assert operator.get("/api/auth/me").json()["user"]["role"] == "operator"
    # Operator still blocked from admin endpoints
    assert operator.get("/api/admin/users").status_code == 403
    assert operator.get("/api/admin/connection").status_code == 403
    assert operator.get("/api/graph/connection").status_code == 403
    # Operator allowed to delete nonexistent empty project scope without 403
    del_resp = operator.delete("/api/ingest/project/NONEXISTENT_EMPTY_CHK")
    assert del_resp.status_code == 200


def test_admin_user_lifecycle_project_scoping_revocation_and_self_guard():
    admin = authenticated_client(app, role="admin")
    roles_resp = admin.get("/api/admin/roles")
    assert roles_resp.status_code == 200
    assert [r["role"] for r in roles_resp.json()["roles"]] == ["viewer", "operator", "admin"]

    # Create a project-scoped operator
    uname = "scoped_op_test"
    admin.delete(f"/api/admin/users/{uname}")  # Ensure clean prior run state
    create_resp = admin.post(
        "/api/admin/users",
        json={
            "username": uname,
            "display_name": "Scoped Operator",
            "role": "operator",
            "password": "ScopedOp#Pass26",
            "allowed_projects": ["SCOPED_ALPHA"],
        },
    )
    assert create_resp.status_code == 200
    assert create_resp.json()["user"]["allowedProjects"] == ["SCOPED_ALPHA"]

    try:
        raw_client = TestClient(app)
        tok = login_token(raw_client, uname, "ScopedOp#Pass26")
        scoped_headers = {"Authorization": f"Bearer {tok}"}

        # Blocked from managing another project namespace
        r_denied = raw_client.delete("/api/ingest/project/OTHER_BETA", headers=scoped_headers)
        assert r_denied.status_code == 403

        # Allowed on its scoped namespace
        r_allowed = raw_client.delete("/api/ingest/project/SCOPED_ALPHA", headers=scoped_headers)
        assert r_allowed.status_code == 200

        # Tampered JWT rejected cleanly
        bad_headers = {"Authorization": f"Bearer {tok[:-4]}XXXX"}
        assert raw_client.get("/api/auth/me", headers=bad_headers).status_code == 401

        # Logout revokes JWT immediately
        assert raw_client.post("/api/auth/logout", headers=scoped_headers).status_code == 200
        assert raw_client.get("/api/auth/me", headers=scoped_headers).status_code == 401

        # Disabled account cannot sign in and fresh token invalidates if disabled mid-session
        tok2 = login_token(raw_client, uname, "ScopedOp#Pass26")
        assert admin.patch(f"/api/admin/users/{uname}", json={"disabled": True}).status_code == 200
        assert raw_client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code == 401
        assert raw_client.post(
            "/api/auth/login",
            json={"username": uname, "password": "ScopedOp#Pass26"},
        ).status_code == 401

        # Self-protection: admin cannot delete or disable own active account
        assert admin.delete("/api/admin/users/admin").status_code == 400
        assert admin.patch("/api/admin/users/admin", json={"disabled": True}).status_code == 400
    finally:
        admin.delete(f"/api/admin/users/{uname}")


def test_dedicated_neo4j_reader_rejects_database_writes():
    settings = get_settings()
    admin = authenticated_client(app, role="admin")
    conn = admin.get("/api/admin/connection")
    assert conn.status_code == 200
    cinfo = conn.json()
    assert cinfo["connected"] is True
    assert cinfo["readAccessMode"] == "READ_ACCESS"
    assert cinfo["readUser"] == settings.neo4j_read_user
    assert cinfo["separateReadUser"] is (settings.neo4j_read_user != settings.neo4j_write_user)

    # 1. Backend read guard rejects mutating Cypher
    with pytest.raises(DatabaseUnavailableError):
        db_manager.run_read("CREATE (n:BlockedReadWrite {id: 'blocked'}) RETURN n")

    # 2. Direct Bolt driver read_session with READ_ACCESS rejects writes even bypassing run_read()
    with db_manager._read_driver.session(
        database=settings.neo4j_database,
        default_access_mode=neo4j.READ_ACCESS,
    ) as read_sess:
        with pytest.raises(Neo4jError):
            read_sess.run("CREATE (n:BlockedDirectBolt {id: 'blocked'}) RETURN n").consume()


def test_demo_viewer_endpoint_issues_strictly_read_only_token():
    anon = TestClient(app)
    r = anon.post("/api/auth/demo")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "viewer"
    hdr = {"Authorization": f"Bearer {body['accessToken']}"}
    assert anon.get("/api/graph/stats", headers=hdr).status_code == 200
    assert anon.post("/api/ingest/samples", headers=hdr).status_code == 403
    assert anon.get("/api/admin/users", headers=hdr).status_code == 403
