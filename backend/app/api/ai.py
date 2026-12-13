"""API endpoint for safe, grounded natural-language knowledge graph exploration."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.ai.pipeline import run_nl_query
from app.auth.service import require_role
from app.config import Settings, get_settings
from app.db.neo4j_client import Neo4jManager

router = APIRouter(
    prefix="/api/ai",
    tags=["ai"],
    dependencies=[Depends(require_role("viewer", "operator", "admin"))],
)


def get_db_manager() -> Neo4jManager:
    from app.main import db_manager
    return db_manager


class AIQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    project: Optional[str] = Field(default=None, max_length=80)


@router.post("/query")
async def query_knowledge_graph(
    payload: AIQueryRequest,
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    return await run_nl_query(payload.question, db=db, settings=settings, project=payload.project)
