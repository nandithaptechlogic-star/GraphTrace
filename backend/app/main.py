"""CogniVex FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.admin import router as admin_router
from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.collab import router as collab_router
from app.api.graph import router as graph_router
from app.api.impact import router as impact_router
from app.api.ingest import router as ingest_router
from app.auth.service import get_auth_store
from app.collab.store import get_collab_store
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
    for warning in settings.get_security_warnings():
        logging.getLogger("cognivex.security").warning("SECURITY CONFIG: %s", warning)
    get_auth_store(settings)
    get_collab_store(settings)
    db_manager.provision_reader_account()
    yield
    db_manager.close()


_is_local = settings.app_env.lower() == "local"
app = FastAPI(
    title="CogniVex Enterprise Knowledge Graph API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _is_local else None,
    redoc_url="/redoc" if _is_local else None,
    openapi_url="/openapi.json" if _is_local else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex.strip() or None,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Ingest-Key"],
)

app.add_middleware(
    RateLimitAndSecurityMiddleware,
    requests_per_minute=settings.rate_limit_per_minute,
    is_production=not _is_local,
)

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(collab_router)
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
        "authEnabled": True,
        "demoViewerEnabled": settings.auth_demo_viewer_enabled,
    }


_frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if settings.app_env != "local" and _frontend_dist.is_dir():
    _assets_dir = _frontend_dist / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = (_frontend_dist / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(_frontend_dist.resolve()):
            return FileResponse(str(candidate))
        return FileResponse(str(_frontend_dist / "index.html"))
