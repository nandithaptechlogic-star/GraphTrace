"""Read-only API endpoints for interactive graph exploration, search, and provenance."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.service import AuthenticatedUser, enforce_project_permission, get_current_user, require_role
from app.config import Settings, get_settings
from app.db.neo4j_client import Neo4jManager
from app.graph.queries import (
    expand_node_neighborhood,
    get_connection_overview,
    get_graph_stats,
    get_group_clusters,
    get_node_details,
    get_overview_subgraph,
    search_entities,
)

router = APIRouter(
    prefix="/api/graph",
    tags=["graph"],
    dependencies=[Depends(require_role("viewer", "operator", "admin"))],
)


def get_db_manager() -> Neo4jManager:
    from app.main import db_manager
    return db_manager


def _enforce_read_scope(user: AuthenticatedUser, project_or_system: Optional[str] = None, node_id: Optional[str] = None) -> None:
    """Restrict read endpoints to allowed_projects when wildcard '*' is not granted."""
    if "*" in user.allowed_projects:
        return
    target = (project_or_system or "").strip().upper() or None
    if not target and node_id:
        parts = node_id.split(":")
        if len(parts) >= 3 and parts[1].strip():
            target = parts[1].strip().upper()
    if not target:
        raise HTTPException(
            status_code=403,
            detail=f"User '{user.username}' must specify an allowed project scope.",
        )
    enforce_project_permission(user, target)


@router.get("/stats")
def graph_stats(
    project: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Neo4jManager = Depends(get_db_manager),
):
    _enforce_read_scope(user, project_or_system=project)
    return get_graph_stats(db, project=project)


@router.get("/connection", dependencies=[Depends(require_role("admin"))])
def graph_connection(
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    return get_connection_overview(db, settings)


@router.get("/overview")
def graph_overview(
    level: str = Query(default="system"),
    limit: int = Query(default=120, ge=10, le=500),
    offset: int = Query(default=0, ge=0, le=50000),
    cursor: Optional[str] = Query(default=None),
    program_id: Optional[str] = Query(default=None),
    system_id: Optional[str] = Query(default=None),
    node_types: Optional[List[str]] = Query(default=None),
    rel_types: Optional[List[str]] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    _enforce_read_scope(user, project_or_system=system_id)
    if program_id and "*" not in user.allowed_projects:
        _enforce_read_scope(user, node_id=program_id)
    try:
        return get_overview_subgraph(
            db,
            settings,
            level=level,
            limit=limit,
            offset=offset,
            program_id=program_id,
            system_id=system_id,
            node_types=node_types,
            rel_types=rel_types,
            cursor=cursor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/groups")
def graph_groups(
    group_by: str = Query(default="system"),
    limit: int = Query(default=80, ge=5, le=200),
    offset: int = Query(default=0, ge=0, le=10000),
    system_id: Optional[str] = Query(default=None),
    node_types: Optional[List[str]] = Query(default=None),
    rel_types: Optional[List[str]] = Query(default=None),
    include_subgraph: bool = Query(default=True),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    _enforce_read_scope(user, project_or_system=system_id)
    try:
        return get_group_clusters(
            db,
            settings,
            group_by=group_by,
            limit=limit,
            offset=offset,
            system_id=system_id,
            node_types=node_types,
            rel_types=rel_types,
            include_subgraph=include_subgraph,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/search")
def graph_search(
    q: str = Query(..., min_length=1, max_length=120),
    node_types: Optional[List[str]] = Query(default=None),
    system_id: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    _enforce_read_scope(user, project_or_system=system_id)
    return {"query": q, "results": search_entities(db, settings, query=q, node_types=node_types, limit=limit, offset=offset, system_id=system_id)}


@router.get("/expand/{node_id:path}")
def graph_expand(
    node_id: str,
    limit: int = Query(default=50, ge=5, le=200),
    offset: int = Query(default=0, ge=0, le=10000),
    cursor: Optional[str] = Query(default=None),
    node_types: Optional[List[str]] = Query(default=None),
    rel_types: Optional[List[str]] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    _enforce_read_scope(user, node_id=node_id)
    try:
        return expand_node_neighborhood(
            db,
            settings,
            node_id=node_id,
            limit=limit,
            offset=offset,
            node_types=node_types,
            rel_types=rel_types,
            cursor=cursor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/node/{node_id:path}")
def graph_node_details(
    node_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Neo4jManager = Depends(get_db_manager),
):
    _enforce_read_scope(user, node_id=node_id)
    try:
        return get_node_details(db, node_id=node_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
