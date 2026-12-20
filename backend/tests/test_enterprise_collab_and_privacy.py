"""Unit tests for superadmin privacy wall, company admin auto-ownership, 1:N linking, silent edits, AI opt-out, and audit export."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.auth import _check_admin_signup_authorization
from app.api.ingest import _claim_or_enforce_project
from app.auth.service import AuthenticatedUser, AuthStore, get_auth_store, get_current_user
from app.collab.store import CollabStore, get_collab_store
from app.config import Settings, get_settings
from app.main import app


def test_enterprise_roles_linking_privacy_and_audit_export():
    with tempfile.TemporaryDirectory() as td:
        s = Settings(
            app_env="production",
            ai_provider="gemini",
            ai_allow_external=False,
            auth_db_path=str(Path(td) / "auth.db"),
        )
        astore = AuthStore(s)
        cstore = CollabStore(str(Path(td) / "collab.db"))
        app.dependency_overrides[get_settings] = lambda: s
        app.dependency_overrides[get_auth_store] = lambda: astore
        app.dependency_overrides[get_collab_store] = lambda: cstore

        def as_user(uname: str, role: str, projects: list[str]):
            app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
                username=uname, display_name=uname, role=role, allowed_projects=projects
            )

        try:
            c = TestClient(app)

            # Repo-default bootstrap passwords are never seeded in production
            assert astore.authenticate("admin", "Admin#Cognivex26") is None
            assert astore.authenticate("ingestor", "Operator#Cognivex26") is None
            assert astore.authenticate("explorer", "Viewer#Cognivex26") is None

            # Company admin signup allowed; superadmin signup requires invite code
            _check_admin_signup_authorization("admin", "", s)
            try:
                _check_admin_signup_authorization("superadmin", "", s)
                raise AssertionError("Expected 403 for superadmin self-signup")
            except HTTPException as exc:
                assert exc.status_code == 403

            # Company admin auto-claims new project, blocked from existing tenant project
            boss = astore.create_user("boss_a", "Boss A", "admin", "StrongPass!1", allowed_projects=[], company="AlphaCo")
            assert boss["allowedProjects"] == []
            u_boss = AuthenticatedUser(username="boss_a", display_name="Boss A", role="admin", allowed_projects=[])
            db_empty = MagicMock()
            db_empty.run_read.return_value = [{"cnt": 0}]
            _claim_or_enforce_project(u_boss, "ALPHA_APP", db_empty, astore)
            assert "ALPHA_APP" in u_boss.allowed_projects

            db_taken = MagicMock()
            db_taken.run_read.return_value = [{"cnt": 5}]
            try:
                _claim_or_enforce_project(u_boss, "BETA_APP", db_taken, astore)
                raise AssertionError("Expected 403 on existing tenant project")
            except HTTPException as exc:
                assert exc.status_code == 403

            # Superadmin sees company/role counts only, blocked from all tenant data
            as_user("site_owner", "superadmin", [])
            ov = c.get("/api/admin/overview")
            assert ov.status_code == 200
            for path in (
                "/api/graph/stats",
                "/api/impact/prog:ALPHA_APP:MAIN",
                "/api/collab/shares",
                "/api/collab/nodes/prog:ALPHA_APP:MAIN/note",
                "/api/collab/activity",
                "/api/ingest/jobs",
            ):
                assert c.get(path).status_code == 403
            assert c.post("/api/ai/query", json={"question": "Overview?"}).status_code == 403

            # 1-Admin -> Many-Operators (many admins -> 1 operator returns 409)
            as_user("boss_a", "admin", ["ALPHA_APP"])
            r1 = c.post("/api/collab/links/request", json={"operator_username": "op1"}).json()["link"]
            r2 = c.post("/api/collab/links/request", json={"operator_username": "op2"}).json()["link"]
            as_user("op1", "operator", ["ALPHA_APP"])
            assert c.post("/api/collab/links/accept", json={"link_id": r1["id"]}).status_code == 200
            as_user("op2", "operator", ["ALPHA_APP"])
            assert c.post("/api/collab/links/accept", json={"link_id": r2["id"]}).status_code == 200

            as_user("boss_b", "admin", ["BETA_APP"])
            r3 = c.post("/api/collab/links/request", json={"operator_username": "op1"}).json()["link"]
            as_user("op1", "operator", ["ALPHA_APP"])
            assert c.post("/api/collab/links/accept", json={"link_id": r3["id"]}).status_code == 409

            # Silent admin edit leaks zero metadata to non-admins; SHA-256 export works
            as_user("boss_a", "admin", ["ALPHA_APP"])
            assert c.put("/api/collab/nodes/prog:ALPHA_APP:MAIN/note", json={"note": "silent", "project_name": "ALPHA_APP"}).status_code == 200
            exp = c.get("/api/collab/activity/export").json()
            assert len(exp["integritySha256"]) == 64 and exp["count"] >= 1

            as_user("op1", "operator", ["ALPHA_APP"])
            note = c.get("/api/collab/nodes/prog:ALPHA_APP:MAIN/note").json()
            assert set(note.keys()) == {"nodeId", "note"}
            assert c.get("/api/collab/nodes/prog:BETA_APP:MAIN/note").status_code == 403

            # External AI privacy opt-out
            ai = c.post("/api/ai/query", json={"question": "Overview?", "project": "ALPHA_APP"})
            assert ai.status_code == 200 and ai.json()["providerUsed"] == "disabled-by-privacy-policy"

            # Cross-tenant ingest job privacy
            fake_jobs = [
                {"jobId": "j1", "projectName": "ALPHA_APP", "createdBy": "boss_a", "status": "completed"},
                {"jobId": "j2", "projectName": "BETA_APP", "createdBy": "boss_b", "status": "completed"},
            ]
            with patch("app.api.ingest.ingest_job_manager.list_jobs", return_value=fake_jobs), \
                 patch("app.api.ingest.ingest_job_manager.get_job", side_effect=lambda jid: next(j for j in fake_jobs if j["jobId"] == jid)):
                as_user("boss_a", "admin", ["ALPHA_APP"])
                assert [j["jobId"] for j in c.get("/api/ingest/jobs").json()["jobs"]] == ["j1"]
                assert c.get("/api/ingest/jobs/j2").status_code == 403
        finally:
            app.dependency_overrides.clear()


def test_demo_endpoint_remains_blocked_from_live_db():
    c = TestClient(app)
    assert c.post("/api/auth/demo").status_code == 403
