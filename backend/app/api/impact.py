"""API endpoint for upstream and downstream dependency & impact analysis."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.service import AuthenticatedUser, enforce_project_permission, get_current_user, require_role
from app.config import Settings, get_settings
from app.db.neo4j_client import Neo4jManager
from app.graph.impact import analyze_impact

router = APIRouter(
    prefix="/api/impact",
    tags=["impact"],
    dependencies=[Depends(require_role("viewer", "operator", "admin"))],
)


def get_db_manager() -> Neo4jManager:
    from app.main import db_manager
    return db_manager


def _extract_node_project(node_id: str) -> str | None:
    parts = (node_id or "").split(":")
    if len(parts) >= 3 and parts[1].strip():
        return parts[1].strip().upper()
    return None


@router.get("/{node_id:path}")
def get_entity_impact(
    node_id: str,
    direction: Literal["upstream", "downstream", "both"] = Query(default="both"),
    max_depth: int = Query(default=4, ge=1, le=8),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    proj = _extract_node_project(node_id)
    if proj:
        enforce_project_permission(user, proj)
    elif user.role != "admin" and "*" not in user.allowed_projects:
        raise HTTPException(status_code=403, detail="Project scope is required for this account.")
    try:
        return analyze_impact(
            db=db,
            settings=settings,
            node_id=node_id,
            direction=direction,
            max_depth=max_depth,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
