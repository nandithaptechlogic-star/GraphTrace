"""Bounded asynchronous ingestion job manager with progress tracking, duplicate prevention, and cancellation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from app.config import Settings
from app.db.neo4j_client import Neo4jManager
from app.graph.queries import invalidate_graph_cache
from app.ingestion.project_ingestor import (
    GITHUB_URL_RE,
    MAX_ASYNC_PROJECT_FILES,
    IngestionCancelledError,
    ProjectIngestionError,
    ingest_github_repo,
    ingest_zip_archive,
)


class DuplicateJobError(RuntimeError):
    """Raised when an ingestion job for the same project namespace is already active."""


@dataclass
class IngestJobRecord:
    job_id: str
    origin: str
    project_name: str
    created_by: str
    status: str = "queued"  # queued | running | completed | failed | cancelled
    stage: str = "queued"
    discovered_files: int = 0
    processed_files: int = 0
    succeeded_files: int = 0
    failed_files: int = 0
    skipped_files: int = 0
    current_file: Optional[str] = None
    error: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    cancel_requested: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)

    def to_dict(self) -> Dict[str, Any]:
        pct = 0
        if self.status == "completed":
            pct = 100
        elif self.discovered_files > 0:
            pct = min(99, int((self.processed_files / self.discovered_files) * 100))
        return {
            "jobId": self.job_id,
            "origin": self.origin,
            "projectName": self.project_name,
            "createdBy": self.created_by,
            "status": self.status,
            "stage": self.stage,
            "discoveredFiles": self.discovered_files,
            "processedFiles": self.processed_files,
            "succeededFiles": self.succeeded_files,
            "failedFiles": self.failed_files,
            "skippedFiles": self.skipped_files,
            "percent": pct,
            "currentFile": self.current_file,
            "cancelRequested": self.cancel_requested,
            "error": self.error,
            "result": self.result,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
        }


class IngestJobManager:
    """Thread-bounded background ingestion coordinator."""

    def __init__(self, max_workers: int = 2, max_history: int = 50) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="cognivex-ingest")
        self._lock = threading.Lock()
        self._jobs: Dict[str, IngestJobRecord] = {}
        self._order: List[str] = []
        self._max_history = max_history

    def _register_job(self, origin: str, project_name: str, created_by: str) -> IngestJobRecord:
        proj_key = (project_name or "DEFAULT").strip().upper()
        with self._lock:
            for existing in self._jobs.values():
                if existing.project_name == proj_key and existing.status in ("queued", "running"):
                    raise DuplicateJobError(
                        f"An ingestion job ({existing.job_id}) is already {existing.status} for project '{proj_key}'."
                    )
            job = IngestJobRecord(
                job_id=f"job-{uuid.uuid4().hex[:12]}",
                origin=origin,
                project_name=proj_key,
                created_by=created_by,
            )
            self._jobs[job.job_id] = job
            self._order.append(job.job_id)
            while len(self._order) > self._max_history:
                oldest = self._order[0]
                if self._jobs.get(oldest) and self._jobs[oldest].status in ("queued", "running"):
                    break
                self._order.pop(0)
                self._jobs.pop(oldest, None)
            return job

    def _update_progress(self, job: IngestJobRecord, payload: Dict[str, Any]) -> None:
        with self._lock:
            if "discoveredFiles" in payload:
                job.discovered_files = int(payload["discoveredFiles"])
            if "processedFiles" in payload:
                job.processed_files = int(payload["processedFiles"])
            if "succeededFiles" in payload:
                job.succeeded_files = int(payload["succeededFiles"])
            if "failedFiles" in payload:
                job.failed_files = int(payload["failedFiles"])
            if "skippedFiles" in payload:
                job.skipped_files = int(payload["skippedFiles"])
            if "currentFile" in payload:
                job.current_file = payload["currentFile"]
            if "stage" in payload:
                job.stage = str(payload["stage"])

    def submit_zip_job(
        self,
        db: Neo4jManager,
        settings: Settings,
        temp_zip_path: Path,
        archive_name: str,
        explicit_system: Optional[str],
        created_by: str,
    ) -> Dict[str, Any]:
        proj_name = (explicit_system or Path(archive_name).stem or "DEFAULT").strip().upper()
        job = self._register_job(origin="zip", project_name=proj_name, created_by=created_by)

        def _worker() -> None:
            with self._lock:
                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.stage = "cancelled"
                    job.finished_at = time.time()
                    temp_zip_path.unlink(missing_ok=True)
                    return
                job.status = "running"
                job.stage = "extracting"
                job.started_at = time.time()
            try:
                res = ingest_zip_archive(
                    db=db,
                    zip_source=temp_zip_path,
                    archive_name=archive_name,
                    settings=settings,
                    explicit_system=explicit_system,
                    max_files=MAX_ASYNC_PROJECT_FILES,
                    cancel_event=job.cancel_event,
                    progress_cb=lambda p: self._update_progress(job, p),
                )
                invalidate_graph_cache()
                with self._lock:
                    job.status = "completed"
                    job.stage = "completed"
                    job.discovered_files = int(res.get("discoveredFiles") or job.discovered_files)
                    job.processed_files = int(res.get("processed") or job.discovered_files)
                    job.succeeded_files = int(res.get("succeeded") or 0)
                    job.failed_files = int(res.get("failed") or 0)
                    job.skipped_files = int(res.get("skippedUnsupportedCount") or 0)
                    job.result = res
                    job.finished_at = time.time()
            except IngestionCancelledError as exc:
                with self._lock:
                    job.status = "cancelled"
                    job.stage = "cancelled"
                    job.error = str(exc)
                    job.finished_at = time.time()
            except Exception as exc:
                with self._lock:
                    job.status = "failed"
                    job.stage = "failed"
                    job.error = str(exc)
                    job.finished_at = time.time()
            finally:
                temp_zip_path.unlink(missing_ok=True)

        self._executor.submit(_worker)
        return job.to_dict()

    def submit_github_job(
        self,
        db: Neo4jManager,
        settings: Settings,
        repo_url: str,
        branch: Optional[str],
        access_token: Optional[str],
        explicit_system: Optional[str],
        created_by: str,
    ) -> Dict[str, Any]:
        if not GITHUB_URL_RE.match((repo_url or "").strip()):
            raise ProjectIngestionError(
                "Invalid GitHub URL. Use HTTPS format: https://github.com/<owner>/<repository>"
            )
        repo_slug = repo_url.rstrip("/").split("/")[-1].removesuffix(".git")
        proj_name = (explicit_system or repo_slug or "DEFAULT").strip().upper()
        job = self._register_job(origin="github", project_name=proj_name, created_by=created_by)

        def _worker() -> None:
            with self._lock:
                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.stage = "cancelled"
                    job.finished_at = time.time()
                    return
                job.status = "running"
                job.stage = "cloning"
                job.started_at = time.time()
            try:
                res = ingest_github_repo(
                    db=db,
                    repo_url=repo_url,
                    branch=branch,
                    access_token=access_token,
                    settings=settings,
                    explicit_system=explicit_system,
                    max_files=MAX_ASYNC_PROJECT_FILES,
                    cancel_event=job.cancel_event,
                    progress_cb=lambda p: self._update_progress(job, p),
                )
                invalidate_graph_cache()
                with self._lock:
                    job.status = "completed"
                    job.stage = "completed"
                    job.discovered_files = int(res.get("discoveredFiles") or job.discovered_files)
                    job.processed_files = int(res.get("processed") or job.discovered_files)
                    job.succeeded_files = int(res.get("succeeded") or 0)
                    job.failed_files = int(res.get("failed") or 0)
                    job.skipped_files = int(res.get("skippedUnsupportedCount") or 0)
                    job.result = res
                    job.finished_at = time.time()
            except IngestionCancelledError as exc:
                with self._lock:
                    job.status = "cancelled"
                    job.stage = "cancelled"
                    job.error = str(exc)
                    job.finished_at = time.time()
            except Exception as exc:
                with self._lock:
                    job.status = "failed"
                    job.stage = "failed"
                    job.error = str(exc)
                    job.finished_at = time.time()

        self._executor.submit(_worker)
        return job.to_dict()

    def get_job(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                raise KeyError(f"Ingestion job '{job_id}' not found.")
            return job.to_dict()

    def list_jobs(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self._jobs[jid].to_dict() for jid in reversed(self._order) if jid in self._jobs]

    def cancel_job(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                raise KeyError(f"Ingestion job '{job_id}' not found.")
            if job.status in ("completed", "failed", "cancelled"):
                return job.to_dict()
            job.cancel_requested = True
            job.cancel_event.set()
            if job.status == "queued":
                job.status = "cancelled"
                job.stage = "cancelled"
                job.finished_at = time.time()
            return job.to_dict()


ingest_job_manager = IngestJobManager()
