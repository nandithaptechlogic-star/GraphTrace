"""Shared authentication helper for backend integration tests without bypassing RBAC."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings


ROLE_BOOTSTRAP_CREDENTIALS = {
    "viewer": lambda s: ("explorer", s.auth_bootstrap_viewer_password),
    "operator": lambda s: ("ingestor", s.auth_bootstrap_operator_password),
    "admin": lambda s: ("admin", s.auth_bootstrap_admin_password),
}


def login_token(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, f"Login failed for {username}: {resp.status_code} {resp.text}"
    return str(resp.json()["accessToken"])


def authenticated_client(app: FastAPI, role: str = "admin") -> TestClient:
    settings = get_settings()
    if role not in ROLE_BOOTSTRAP_CREDENTIALS:
        raise ValueError(f"Unknown test role: {role}")
    username, password = ROLE_BOOTSTRAP_CREDENTIALS[role](settings)
    client = TestClient(app)
    token = login_token(client, username, password)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client
