"""CogniVex FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.ai import router as ai_router
from app.api.graph import router as graph_router
from app.api.impact import router as impact_router
from app.api.ingest import router as ingest_router
from app.config import get_settings
from app.db.neo4j_client import DatabaseUnavailableError, Neo4jManager
from app.security import RateLimitAndSecurityMiddleware

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

settings = get_settings()
db_manager = Neo4jManager(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    db_manager.close()


app = FastAPI(
    title="CogniVex Enterprise Knowledge Graph API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Ingest-Key"],
)

app.add_middleware(RateLimitAndSecurityMiddleware, requests_per_minute=settings.rate_limit_per_minute)

app.include_router(ingest_router)
app.include_router(graph_router)
app.include_router(ai_router)
app.include_router(impact_router)


@app.exception_handler(DatabaseUnavailableError)
async def database_unavailable_handler(_request, exc: DatabaseUnavailableError):
    return JSONResponse(
        status_code=503,
        content={"error": "database_unavailable", "detail": str(exc)},
    )


@app.get("/api/health")
def health():
    db_status = db_manager.check_health()
    return {
        "status": "ok" if db_status.get("connected") else "degraded",
        "service": "cognivex-backend",
        "neo4j": db_status,
        "ai_provider": settings.ai_provider,
    }


_frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if settings.app_env != "local" and _frontend_dist.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend_dist), html=True), name="frontend")
