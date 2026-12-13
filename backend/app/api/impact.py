"""API endpoint for upstream and downstream dependency & impact analysis."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth.service import require_role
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


@router.get("/{node_id:path}")
def get_entity_impact(
    node_id: str,
    direction: Literal["upstream", "downstream", "both"] = Query(default="both"),
    max_depth: int = Query(default=4, ge=1, le=8),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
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
