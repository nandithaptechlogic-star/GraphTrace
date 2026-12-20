"""Administrator API endpoints for user/role management, Neo4j diagnostics, and migrations."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.service import (
    ROLE_PERMISSIONS,
    VALID_ROLES,
    AuthStore,
    AuthenticatedUser,
    get_auth_store,
    require_role,
)
from app.config import Settings, get_settings
from app.db.neo4j_client import Neo4jManager
from app.graph.queries import get_connection_overview
from app.ingestion.graph_ingestor import migrate_legacy_cobol_nodes

router = APIRouter(
    prefix="/api/admin",
    tags=["admin"],
    dependencies=[Depends(require_role("superadmin"))],
)


@router.get("/overview")
def platform_overview(store: AuthStore = Depends(get_auth_store)):
    """Privacy-safe website owner summary: registered users, companies, and role counts only."""
    return store.get_platform_overview()


def get_db_manager() -> Neo4jManager:
    from app.main import db_manager
    return db_manager


class CreateUserRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=40)
    display_name: str = Field(..., min_length=1, max_length=80)
    role: str = Field(..., min_length=4, max_length=20)
    password: str = Field(..., min_length=8, max_length=256)
    allowed_projects: List[str] = Field(default_factory=lambda: ["*"])


class UpdateUserRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=80)
    role: Optional[str] = Field(default=None, max_length=20)
    allowed_projects: Optional[List[str]] = Field(default=None)
    disabled: Optional[bool] = Field(default=None)
    password: Optional[str] = Field(default=None, min_length=8, max_length=256)


@router.get("/roles")
def list_roles():
    return {
        "roles": [
            {"role": r, "permissions": ROLE_PERMISSIONS[r]}
            for r in VALID_ROLES
        ]
    }


@router.get("/users")
def list_users(store: AuthStore = Depends(get_auth_store)):
    return {"users": store.list_users()}


@router.post("/users")
def create_user(
    payload: CreateUserRequest,
    store: AuthStore = Depends(get_auth_store),
):
    try:
        user = store.create_user(
            username=payload.username,
            display_name=payload.display_name,
            role=payload.role,
            password=payload.password,
            allowed_projects=payload.allowed_projects,
        )
        return {"user": user}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/users/{username}")
def update_user(
    username: str,
    payload: UpdateUserRequest,
    acting: AuthenticatedUser = Depends(require_role("admin")),
    store: AuthStore = Depends(get_auth_store),
):
    try:
        user = store.update_user(
            username=username,
            acting_username=acting.username,
            display_name=payload.display_name,
            role=payload.role,
            allowed_projects=payload.allowed_projects,
            disabled=payload.disabled,
            new_password=payload.password,
        )
        return {"user": user}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/users/{username}")
def delete_user(
    username: str,
    acting: AuthenticatedUser = Depends(require_role("admin")),
    store: AuthStore = Depends(get_auth_store),
):
    try:
        return store.delete_user(username=username, acting_username=acting.username)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/connection")
def admin_neo4j_connection(
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    return get_connection_overview(db, settings)


@router.post("/migrate-cobol")
def run_legacy_cobol_migration(
    target_project: str = "DEFAULT",
    db: Neo4jManager = Depends(get_db_manager),
):
    return migrate_legacy_cobol_nodes(db, target_project=target_project)
