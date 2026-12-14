"""Read-only API endpoints for interactive graph exploration, search, and provenance."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.service import require_role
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


@router.get("/stats")
def graph_stats(
    project: Optional[str] = Query(default=None),
    db: Neo4jManager = Depends(get_db_manager),
):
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
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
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
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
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
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    return {"query": q, "results": search_entities(db, settings, query=q, node_types=node_types, limit=limit, offset=offset, system_id=system_id)}


@router.get("/expand/{node_id:path}")
def graph_expand(
    node_id: str,
    limit: int = Query(default=50, ge=5, le=200),
    offset: int = Query(default=0, ge=0, le=10000),
    cursor: Optional[str] = Query(default=None),
    node_types: Optional[List[str]] = Query(default=None),
    rel_types: Optional[List[str]] = Query(default=None),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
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
    db: Neo4jManager = Depends(get_db_manager),
):
    try:
        return get_node_details(db, node_id=node_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
