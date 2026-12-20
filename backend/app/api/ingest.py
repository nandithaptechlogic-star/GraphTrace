"""API endpoints for COBOL, SQL DDL, ZIP, folder, and GitHub repository ingestion."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
import ipaddress
import re
import socket
import tempfile
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.auth.service import AuthStore, AuthenticatedUser, enforce_project_permission, get_auth_store, require_role
from app.config import Settings, get_settings
from app.db.neo4j_client import Neo4jManager
from app.db.schema import ensure_schema
from app.ingestion.code_parser import CODE_PARSER_EXTENSIONS, MANIFEST_NAMES
from app.ingestion.graph_ingestor import delete_project_graph, ingest_directory, migrate_legacy_cobol_nodes
from app.ingestion.job_manager import DuplicateJobError, ingest_job_manager
from app.ingestion.mariadb_ingestor import MariaDBIngestionError, ingest_mariadb_schema
from app.ingestion.parser_service import ALLOWED_UPLOAD_EXTENSIONS
from app.ingestion.project_ingestor import (
    IGNORED_DIRS,
    MAX_ARCHIVE_BYTES,
    STREAM_CHUNK_BYTES,
    ProjectIngestionError,
    discover_and_ingest_project,
    ingest_github_repo,
    ingest_zip_archive,
)

router = APIRouter(prefix="/api/ingest", tags=["ingestion"])


def get_db_manager() -> Neo4jManager:
    from app.main import db_manager
    return db_manager


def verify_ingest_key(
    x_ingest_key: Optional[str] = Header(default=None, alias="X-Ingest-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    if settings.ingest_api_key and x_ingest_key != settings.ingest_api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Ingest-Key header.")


def _claim_or_enforce_project(
    user: AuthenticatedUser,
    project_name: Optional[str],
    db: Neo4jManager,
    auth_store: AuthStore,
) -> None:
    """Allow an admin or operator to claim a brand-new project name and record ownership; enforce scope for existing projects."""
    target = (project_name or "DEFAULT").strip().upper()
    if user.role in ("admin", "operator"):
        try:
            existing = db.run_read(
                "MATCH (n) WHERE toUpper(coalesce(n.projectName, '')) = $proj RETURN count(n) AS cnt",
                {"proj": target},
            )
            count = int(existing[0]["cnt"]) if existing else 0
        except Exception:
            count = 1
        if count == 0:
            auth_store.set_project_owner(target, user.username, user.role)
            if "*" not in user.allowed_projects and target not in [p.upper() for p in user.allowed_projects]:
                auth_store.grant_project_access(user.username, target)
                user.allowed_projects.append(target)
            return
    enforce_project_permission(user, target)


class GitHubIngestRequest(BaseModel):
    repo_url: str = Field(..., min_length=4, max_length=300)
    branch: Optional[str] = Field(default=None, max_length=120)
    access_token: Optional[str] = Field(default=None, max_length=256)
    system_name: Optional[str] = Field(default=None, max_length=80)


@router.post("/samples", dependencies=[Depends(verify_ingest_key)])
def ingest_bundled_samples(
    system_name: Optional[str] = Form(default=None),
    include_schemas: bool = Form(default=False),
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    enforce_project_permission(user, system_name or "DEFAULT")
    samples_dir = Path(__file__).resolve().parent.parent.parent.parent / "samples"
    migrate_legacy_cobol_nodes(db, target_project="DEFAULT")
    if include_schemas:
        return discover_and_ingest_project(
            db=db,
            root_dir=samples_dir,
            settings=settings,
            origin="samples",
            explicit_system=system_name,
            exclude_edge_cases=True,
        )
    return ingest_directory(
        db,
        samples_dir,
        settings=settings,
        explicit_system=system_name,
        project_name=(system_name.strip().upper() if system_name and system_name.strip() else "DEFAULT"),
    )


MAX_UPLOAD_FILES = 500
MAX_TOTAL_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MiB aggregate upload cap


@router.post("/files", dependencies=[Depends(verify_ingest_key)])
async def ingest_uploaded_files(
    files: List[UploadFile] = File(...),
    relative_paths: Optional[List[str]] = Form(default=None),
    system_name: Optional[str] = Form(default=None),
    origin: str = Form(default="upload"),
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    _claim_or_enforce_project(user, system_name, db, auth_store)
    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one .cbl, .cob, .cpy, .sql, or .ddl file.")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files uploaded ({len(files)}). Maximum allowed per request is {MAX_UPLOAD_FILES}.",
        )

    ensure_schema(db)
    pre_errors = []
    total_upload_bytes = 0
    with tempfile.TemporaryDirectory(prefix="cognivex_ingest_") as tmpdir:
        tmp_path = Path(tmpdir).resolve()
        accepted = 0

        for idx, upload in enumerate(files):
            raw_rel = (
                relative_paths[idx]
                if relative_paths and idx < len(relative_paths) and relative_paths[idx].strip()
                else (upload.filename or "unnamed")
            )
            norm_rel = raw_rel.replace("\\", "/").lstrip("/")
            parts = PurePosixPath(norm_rel).parts
            if ".." in parts or re.match(r"^[A-Za-z]:", norm_rel):
                pre_errors.append({"file": raw_rel, "status": "error", "error": "Invalid relative path."})
                continue

            if origin == "folder" and any(part in IGNORED_DIRS for part in parts[:-1]):
                continue

            ext = Path(norm_rel).suffix.lower()
            allowed_here = ALLOWED_UPLOAD_EXTENSIONS | CODE_PARSER_EXTENSIONS
            is_manifest = Path(norm_rel).name in MANIFEST_NAMES
            if ext not in allowed_here and not is_manifest:
                if origin == "folder":
                    pre_errors.append(
                        {
                            "file": norm_rel,
                            "status": "skipped",
                            "error": f"Skipped non-source file '{ext or Path(norm_rel).name}'.",
                        }
                    )
                else:
                    pre_errors.append(
                        {
                            "file": norm_rel,
                            "status": "error",
                            "error": f"Unsupported file extension '{ext}'. Allowed: .cbl, .cob, .cpy, .sql, .ddl, .py, .js, .jsx, .ts, .tsx, .html, .rs",
                        }
                    )
                continue

            raw = await upload.read()
            if len(raw) == 0:
                pre_errors.append({"file": norm_rel, "status": "error", "error": "Uploaded file is empty."})
                continue
            if len(raw) > settings.cobol_max_file_bytes:
                pre_errors.append(
                    {
                        "file": norm_rel,
                        "status": "error",
                        "error": f"File exceeds max size of {settings.cobol_max_file_bytes} bytes.",
                    }
                )
                continue
            total_upload_bytes += len(raw)
            if total_upload_bytes > MAX_TOTAL_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"Aggregate upload exceeds {MAX_TOTAL_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
                )

            dest = (tmp_path / norm_rel).resolve()
            if not dest.is_relative_to(tmp_path):
                pre_errors.append({"file": norm_rel, "status": "error", "error": "Invalid path target."})
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
            accepted += 1

        if accepted == 0:
            return {
                "origin": origin,
                "processed": len(pre_errors),
                "succeeded": 0,
                "failed": len(pre_errors),
                "results": pre_errors,
            }

        summary = discover_and_ingest_project(
            db=db,
            root_dir=tmp_path,
            settings=settings,
            origin=origin,
            explicit_system=system_name,
        )
        summary["results"] = pre_errors + summary["results"]
        summary["processed"] = len(summary["results"])
        summary["failed"] = sum(1 for r in summary["results"] if r.get("status") == "error")
        summary["succeeded"] = sum(1 for r in summary["results"] if r.get("status") == "ok")
        return summary


@router.post("/zip", dependencies=[Depends(verify_ingest_key)])
async def ingest_project_zip(
    file: UploadFile = File(...),
    system_name: Optional[str] = Form(default=None),
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    fname = Path(file.filename or "project.zip").name
    _claim_or_enforce_project(user, system_name or Path(fname).stem, db, auth_store)
    if Path(fname).suffix.lower() != ".zip":
        raise HTTPException(status_code=400, detail="Upload a .zip archive file.")

    try:
        with tempfile.TemporaryDirectory(prefix="cognivex_zip_upload_") as tmpdir:
            zip_path = Path(tmpdir) / fname
            total_read = 0
            with open(zip_path, "wb") as out:
                while True:
                    chunk = await file.read(STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    total_read += len(chunk)
                    if total_read > MAX_ARCHIVE_BYTES:
                        raise ProjectIngestionError(
                            f"ZIP archive exceeds {MAX_ARCHIVE_BYTES // (1024 * 1024)} MB limit."
                        )
                    out.write(chunk)

            return ingest_zip_archive(
                db=db,
                zip_source=zip_path,
                archive_name=fname,
                settings=settings,
                explicit_system=system_name,
            )
    except ProjectIngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class MariaDBIngestRequest(BaseModel):
    host: str = Field(default="127.0.0.1", min_length=1, max_length=120)
    port: int = Field(default=3306, ge=1, le=65535)
    user: str = Field(..., min_length=1, max_length=120)
    password: str = Field(default="", max_length=256)
    database: str = Field(..., min_length=1, max_length=120)
    system_name: Optional[str] = Field(default=None, max_length=80)


def _validate_mariadb_host(host: str, settings: Settings) -> None:
    """Block SSRF targets (loopback, link-local metadata, private/reserved IPs) outside local dev."""
    if settings.app_env.lower() == "local":
        return
    raw_host = (host or "").strip()
    if not raw_host or raw_host.lower() in ("localhost", "ip6-localhost"):
        raise HTTPException(status_code=400, detail="Localhost and internal database hosts are blocked in production.")
    try:
        infos = socket.getaddrinfo(raw_host, None)
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail=f"Unable to resolve MariaDB host '{raw_host}'.") from exc
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise HTTPException(
                status_code=400,
                detail="MariaDB host resolves to a restricted private or internal network address.",
            )


@router.post("/mariadb", dependencies=[Depends(verify_ingest_key)])
def ingest_mariadb_database(
    payload: MariaDBIngestRequest,
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    _validate_mariadb_host(payload.host, settings)
    _claim_or_enforce_project(user, payload.system_name or f"{payload.database}-DATABASE", db, auth_store)
    try:
        return ingest_mariadb_schema(
            db=db,
            host=payload.host,
            port=payload.port,
            user=payload.user,
            password=payload.password,
            database=payload.database,
            system_name=payload.system_name,
        )
    except MariaDBIngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/github", dependencies=[Depends(verify_ingest_key)])
def ingest_github_project(
    payload: GitHubIngestRequest,
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    repo_slug = payload.repo_url.rstrip("/").split("/")[-1].removesuffix(".git")
    _claim_or_enforce_project(user, payload.system_name or repo_slug, db, auth_store)
    try:
        return ingest_github_repo(
            db=db,
            repo_url=payload.repo_url,
            branch=payload.branch,
            access_token=payload.access_token,
            settings=settings,
            explicit_system=payload.system_name,
        )
    except ProjectIngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/project/{project_name}", dependencies=[Depends(verify_ingest_key)])
def delete_project_entities(
    project_name: str,
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    enforce_project_permission(user, project_name)
    if user.role == "operator":
        owner = auth_store.get_project_owner(project_name)
        if not owner or owner["ownerUsername"] != user.username.strip().lower():
            raise HTTPException(
                status_code=403,
                detail="Operators can only delete projects they uploaded. Contact your Admin to remove shared or admin-owned projects.",
            )
    try:
        res = delete_project_graph(db, project_name)
        auth_store.delete_project_owner(project_name)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/jobs")
def list_ingest_jobs(
    user: AuthenticatedUser = Depends(require_role("viewer", "operator", "admin")),
):
    jobs = ingest_job_manager.list_jobs()
    if "*" not in user.allowed_projects:
        allowed = {p.upper() for p in user.allowed_projects}
        jobs = [
            j
            for j in jobs
            if (j.get("projectName") or "").upper() in allowed or j.get("createdBy") == user.username
        ]
    return {"jobs": jobs}


@router.get("/jobs/{job_id}")
def get_ingest_job(
    job_id: str,
    user: AuthenticatedUser = Depends(require_role("viewer", "operator", "admin")),
):
    try:
        job = ingest_job_manager.get_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if job.get("createdBy") != user.username:
        enforce_project_permission(user, job.get("projectName"))
    return job


@router.post("/jobs/{job_id}/cancel", dependencies=[Depends(verify_ingest_key)])
def cancel_ingest_job(
    job_id: str,
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
):
    try:
        job = ingest_job_manager.get_job(job_id)
        enforce_project_permission(user, job.get("projectName"))
        return ingest_job_manager.cancel_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/jobs/zip", status_code=202, dependencies=[Depends(verify_ingest_key)])
async def submit_zip_ingest_job(
    file: UploadFile = File(...),
    system_name: Optional[str] = Form(default=None),
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    fname = file.filename or "project.zip"
    if not fname.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip archives are accepted on this endpoint.")
    _claim_or_enforce_project(user, system_name or Path(fname).stem, db, auth_store)

    total = 0
    tmp_file = tempfile.NamedTemporaryFile(prefix="cognivex_async_zip_", suffix=".zip", delete=False)
    tmp_path = Path(tmp_file.name)
    try:
        with tmp_file:
            while True:
                chunk = await file.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_ARCHIVE_BYTES:
                    raise HTTPException(
                        status_code=400,
                        detail=f"ZIP archive exceeds {MAX_ARCHIVE_BYTES // (1024 * 1024)} MB limit.",
                    )
                tmp_file.write(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="Uploaded ZIP archive is empty.")
        return ingest_job_manager.submit_zip_job(
            db=db,
            settings=settings,
            temp_zip_path=tmp_path,
            archive_name=fname,
            explicit_system=system_name,
            created_by=user.username,
        )
    except DuplicateJobError as exc:
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except HTTPException:
        tmp_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/jobs/github", status_code=202, dependencies=[Depends(verify_ingest_key)])
def submit_github_ingest_job(
    payload: GitHubIngestRequest,
    user: AuthenticatedUser = Depends(require_role("operator", "admin")),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
    auth_store: AuthStore = Depends(get_auth_store),
):
    repo_slug = payload.repo_url.rstrip("/").split("/")[-1].removesuffix(".git")
    _claim_or_enforce_project(user, payload.system_name or repo_slug, db, auth_store)
    try:
        return ingest_job_manager.submit_github_job(
            db=db,
            settings=settings,
            repo_url=payload.repo_url,
            branch=payload.branch,
            access_token=payload.access_token,
            explicit_system=payload.system_name,
            created_by=user.username,
        )
    except DuplicateJobError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProjectIngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
