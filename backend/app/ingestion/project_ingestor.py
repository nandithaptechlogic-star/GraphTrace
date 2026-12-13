"""Unified project ingestion for GitHub repositories, ZIP archives, and folder trees."""

from __future__ import annotations

import base64
import io
import logging
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import threading
from typing import Any, Callable, Dict, List, Optional, Union
from urllib.parse import quote
import zipfile

from app.config import Settings
from app.db.neo4j_client import Neo4jManager
from app.db.schema import ensure_schema
from app.ingestion.code_ingestor import ingest_parsed_code_project
from app.ingestion.code_parser import CODE_PARSER_EXTENSIONS, MANIFEST_NAMES, parse_code_artifact
from app.ingestion.graph_ingestor import (
    ingest_parsed_program,
    migrate_legacy_cobol_nodes,
    resolve_project_namespace,
)
from app.ingestion.parser_service import (
    ALLOWED_SQL_EXTENSIONS,
    COBOL_PROGRAM_EXTENSIONS,
    CobolValidationError,
    parse_cobol_program,
)
from app.ingestion.sql_ingestor import ingest_parsed_sql
from app.ingestion.sql_parser import parse_sql_ddl_file

IGNORED_DIRS = {
    ".git", "node_modules", "dist", "build", "target", "__pycache__",
    ".venv", "venv", "site-packages", "Lib", "Scripts",
    ".idea", ".vscode", ".next", "coverage", ".pytest_cache",
}

MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_SINGLE_EXTRACTED_FILE_BYTES = 5 * 1024 * 1024
MAX_PROJECT_FILES = 1000
MAX_ASYNC_PROJECT_FILES = 5000
STREAM_CHUNK_BYTES = 65536

logger = logging.getLogger("cognivex.ingest")

GITHUB_URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+?)(?:\.git)?/?$"
)


class ProjectIngestionError(ValueError):
    """Raised when a GitHub URL, ZIP archive, or project input fails safety validation."""


class IngestionCancelledError(RuntimeError):
    """Raised when an asynchronous ingestion job is cancelled by the operator."""


def _sanitize_token_text(text: str, token: Optional[str], extra_secrets: Optional[List[str]] = None) -> str:
    if not token and not extra_secrets:
        return text
    redacted = text
    if token:
        redacted = redacted.replace(token, "***")
        encoded = quote(token, safe="")
        if encoded and encoded != token:
            redacted = redacted.replace(encoded, "***")
    for sec in extra_secrets or []:
        if sec:
            redacted = redacted.replace(sec, "***")
    return redacted


def discover_and_ingest_project(
    db: Neo4jManager,
    root_dir: Path,
    settings: Settings,
    origin: str,
    repo_url: Optional[str] = None,
    branch: Optional[str] = None,
    commit: Optional[str] = None,
    explicit_system: Optional[str] = None,
    exclude_edge_cases: bool = False,
    max_files: int = MAX_PROJECT_FILES,
    cancel_event: Optional[threading.Event] = None,
    progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Discover supported COBOL and SQL DDL artifacts recursively and ingest them into Neo4j."""
    ensure_schema(db)

    all_files: List[Path] = []
    for p in sorted(root_dir.rglob("*")):
        if cancel_event is not None and cancel_event.is_set():
            raise IngestionCancelledError("Ingestion job cancelled during file discovery.")
        if not p.is_file():
            continue
        rel_parts = p.relative_to(root_dir).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        if exclude_edge_cases and "edge_cases" in rel_parts:
            continue
        all_files.append(p)
        if len(all_files) > max_files:
            raise ProjectIngestionError(
                f"Project exceeds maximum discoverable file limit ({max_files})."
            )

    if progress_cb is not None:
        progress_cb({"discoveredFiles": len(all_files), "processedFiles": 0, "stage": "parsing"})

    copybook_dirs = sorted({p.parent for p in all_files if p.suffix.lower() == ".cpy"})

    project_meta = {
        "origin": origin,
        "repoUrl": repo_url,
        "branch": branch,
        "commit": commit,
    }

    results: List[Dict[str, Any]] = []
    skipped_unsupported: List[str] = []
    unsupported_by_ext: Dict[str, int] = {}
    copybooks_found: List[str] = []
    parsed_code_batch: List[Dict[str, Any]] = []

    if explicit_system and explicit_system.strip():
        project_ns = explicit_system.strip().upper()
    elif origin == "samples":
        project_ns = "DEFAULT"
    elif repo_url:
        raw_ref = repo_url.rstrip("/")
        stem = Path(raw_ref).stem if raw_ref.lower().endswith(".zip") else raw_ref.split("/")[-1].removesuffix(".git")
        project_ns = (stem or "PROJECT").strip().upper()
    elif origin == "folder" and all_files:
        top_dirs = {p.relative_to(root_dir).parts[0] for p in all_files if len(p.relative_to(root_dir).parts) > 1}
        project_ns = next(iter(top_dirs)).upper() if len(top_dirs) == 1 else "DEFAULT"
    else:
        project_ns = "DEFAULT"

    sql_project_ns = None if (project_ns == "DEFAULT" and origin == "samples") else project_ns
    if origin == "samples":
        migrate_legacy_cobol_nodes(db, target_project="DEFAULT")

    for idx, fpath in enumerate(all_files, start=1):
        if cancel_event is not None and cancel_event.is_set():
            raise IngestionCancelledError(f"Ingestion job cancelled at file {idx}/{len(all_files)}.")
        rel_path = str(fpath.relative_to(root_dir)).replace("\\", "/")
        ext = fpath.suffix.lower()

        if progress_cb is not None and (idx == 1 or idx % 20 == 0 or idx == len(all_files)):
            progress_cb(
                {
                    "discoveredFiles": len(all_files),
                    "processedFiles": idx - 1,
                    "succeededFiles": sum(1 for r in results if r.get("status") == "ok"),
                    "failedFiles": sum(1 for r in results if r.get("status") == "error"),
                    "skippedFiles": sum(unsupported_by_ext.values()),
                    "currentFile": rel_path,
                    "stage": "parsing",
                }
            )

        if ext == ".cpy":
            copybooks_found.append(rel_path)
            continue

        if ext in COBOL_PROGRAM_EXTENSIONS:
            try:
                # Prioritize the program's own directory before sibling copybook directories
                local_cb_dirs = [fpath.parent] + [d for d in copybook_dirs if d != fpath.parent]
                parsed = parse_cobol_program(
                    fpath,
                    copybook_dir=local_cb_dirs[0],
                    settings=settings,
                    extra_copybook_dirs=local_cb_dirs[1:],
                )
                parsed["relativePath"] = rel_path
                res = ingest_parsed_program(
                    db,
                    parsed,
                    explicit_system=explicit_system,
                    project_meta=project_meta,
                    project_name=project_ns,
                )
                res["language"] = "COBOL"
                res["relativePath"] = rel_path
                results.append(res)
            except CobolValidationError as exc:
                results.append(
                    {
                        "file": rel_path,
                        "relativePath": rel_path,
                        "language": "COBOL",
                        "status": "error",
                        "error": str(exc),
                    }
                )
        elif ext in ALLOWED_SQL_EXTENSIONS:
            parsed_sql = parse_sql_ddl_file(fpath, relative_path=rel_path)
            res = ingest_parsed_sql(
                db,
                parsed_sql,
                explicit_system=explicit_system,
                project_meta=project_meta,
                project_name=sql_project_ns,
            )
            res["relativePath"] = rel_path
            results.append(res)
        elif ext in CODE_PARSER_EXTENSIONS or fpath.name in MANIFEST_NAMES:
            parsed_code = parse_code_artifact(fpath, relative_path=rel_path)
            parsed_code["relativePath"] = rel_path
            if parsed_code.get("status") == "ok":
                parsed_code_batch.append(parsed_code)
            results.append(
                {
                    "file": rel_path,
                    "relativePath": rel_path,
                    "language": parsed_code.get("language", "Code"),
                    "status": parsed_code.get("status"),
                    "error": parsed_code.get("error"),
                    "counts": {
                        "classes": len(parsed_code.get("classes") or []),
                        "functions": len(parsed_code.get("functions") or []),
                        "endpoints": len(parsed_code.get("endpoints") or []),
                        "imports": len(parsed_code.get("imports") or []),
                    }
                    if parsed_code.get("status") == "ok"
                    else None,
                }
            )
        else:
            ext_key = ext or "[no-ext]"
            unsupported_by_ext[ext_key] = unsupported_by_ext.get(ext_key, 0) + 1
            if len(skipped_unsupported) < 50:
                skipped_unsupported.append(rel_path)

    code_graph_summary = None
    if parsed_code_batch:
        if progress_cb is not None:
            progress_cb(
                {
                    "discoveredFiles": len(all_files),
                    "processedFiles": len(all_files),
                    "succeededFiles": sum(1 for r in results if r.get("status") == "ok"),
                    "failedFiles": sum(1 for r in results if r.get("status") == "error"),
                    "skippedFiles": sum(unsupported_by_ext.values()),
                    "currentFile": "Neo4j Knowledge Graph",
                    "stage": "writing_graph",
                }
            )
        code_proj = resolve_project_namespace(project_ns, explicit_system)
        code_graph_summary = ingest_parsed_code_project(
            db=db,
            parsed_files=parsed_code_batch,
            project_name=code_proj,
            project_meta=project_meta,
        )

    succeeded = sum(1 for r in results if r.get("status") == "ok")
    failed = sum(1 for r in results if r.get("status") == "error")
    return {
        "origin": origin,
        "projectName": project_ns or (code_graph_summary.get("project") if code_graph_summary else None),
        "repoUrl": repo_url,
        "branch": branch,
        "commit": commit,
        "discoveredFiles": len(all_files),
        "copybooksFound": copybooks_found,
        "skippedUnsupportedCount": sum(unsupported_by_ext.values()),
        "unsupportedByExtension": dict(sorted(unsupported_by_ext.items(), key=lambda kv: -kv[1])),
        "skippedUnsupportedSample": skipped_unsupported[:20],
        "codeGraphSummary": code_graph_summary,
        "processed": len(results),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }


def ingest_zip_archive(
    db: Neo4jManager,
    zip_source: Union[bytes, Path],
    archive_name: str,
    settings: Settings,
    explicit_system: Optional[str] = None,
    max_files: int = MAX_PROJECT_FILES,
    cancel_event: Optional[threading.Event] = None,
    progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Safely extract a project ZIP archive with streamed size, ZIP-slip, and symlink protection."""
    if isinstance(zip_source, Path):
        if not zip_source.exists() or zip_source.stat().st_size == 0:
            raise ProjectIngestionError("Uploaded ZIP archive is empty.")
        archive_size = zip_source.stat().st_size
        zf_input: Union[Path, io.BytesIO] = zip_source
    else:
        if not zip_source:
            raise ProjectIngestionError("Uploaded ZIP archive is empty.")
        archive_size = len(zip_source)
        zf_input = io.BytesIO(zip_source)

    if archive_size > MAX_ARCHIVE_BYTES:
        raise ProjectIngestionError(f"ZIP archive exceeds {MAX_ARCHIVE_BYTES // (1024 * 1024)} MB limit.")

    try:
        zf = zipfile.ZipFile(zf_input)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ProjectIngestionError(f"Corrupt or invalid ZIP archive '{archive_name}': {exc}") from exc

    with zf, tempfile.TemporaryDirectory(prefix="cognivex_zip_") as tmpdir:
        extract_root = Path(tmpdir).resolve()
        infos = zf.infolist()
        if len(infos) > max_files:
            raise ProjectIngestionError(f"ZIP contains {len(infos)} entries (limit {max_files}).")

        total_uncompressed = 0
        for info in infos:
            if cancel_event is not None and cancel_event.is_set():
                raise IngestionCancelledError("ZIP extraction cancelled.")
            if info.is_dir():
                continue
            # Reject symlinks (external_attr Unix mode 0120000)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ProjectIngestionError(f"Unsafe symlink entry rejected in ZIP: {info.filename}")

            if info.file_size > MAX_SINGLE_EXTRACTED_FILE_BYTES:
                raise ProjectIngestionError(
                    f"Declared entry '{info.filename}' exceeds {MAX_SINGLE_EXTRACTED_FILE_BYTES // (1024 * 1024)} MB per-file limit."
                )

            norm_name = info.filename.replace("\\", "/")
            if "\x00" in norm_name:
                raise ProjectIngestionError(f"Invalid null byte in ZIP entry: {info.filename}")
            posix_parts = PurePosixPath(norm_name).parts
            if (
                not posix_parts
                or norm_name.startswith("/")
                or ".." in posix_parts
                or re.match(r"^[A-Za-z]:", norm_name)
            ):
                raise ProjectIngestionError(f"ZIP-slip path traversal rejected: {info.filename}")

            dest = (extract_root / norm_name).resolve()
            if not dest.is_relative_to(extract_root):
                raise ProjectIngestionError(f"ZIP-slip target outside sandbox rejected: {info.filename}")

            dest.parent.mkdir(parents=True, exist_ok=True)
            entry_bytes = 0
            try:
                with zf.open(info, "r") as src, open(dest, "wb") as out:
                    while True:
                        chunk = src.read(STREAM_CHUNK_BYTES)
                        if not chunk:
                            break
                        entry_bytes += len(chunk)
                        total_uncompressed += len(chunk)
                        if entry_bytes > MAX_SINGLE_EXTRACTED_FILE_BYTES:
                            raise ProjectIngestionError(
                                f"Extracted file '{info.filename}' exceeds {MAX_SINGLE_EXTRACTED_FILE_BYTES // (1024 * 1024)} MB per-file limit."
                            )
                        if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                            raise ProjectIngestionError(
                                f"Extracted ZIP size exceeds {MAX_UNCOMPRESSED_BYTES // (1024 * 1024)} MB streamed safety limit."
                            )
                        out.write(chunk)
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError) as exc:
                raise ProjectIngestionError(f"Failed while extracting ZIP entry '{info.filename}': {exc}") from exc

        return discover_and_ingest_project(
            db=db,
            root_dir=extract_root,
            settings=settings,
            origin="zip",
            repo_url=archive_name,
            explicit_system=explicit_system,
            max_files=max_files,
            cancel_event=cancel_event,
            progress_cb=progress_cb,
        )


def ingest_github_repo(
    db: Neo4jManager,
    repo_url: str,
    branch: Optional[str],
    access_token: Optional[str],
    settings: Settings,
    explicit_system: Optional[str] = None,
    max_files: int = MAX_PROJECT_FILES,
    cancel_event: Optional[threading.Event] = None,
    progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Shallow-clone a public or token-authorized private GitHub repository and ingest it."""
    cleaned_url = (repo_url or "").strip()
    m = GITHUB_URL_RE.match(cleaned_url)
    if not m:
        raise ProjectIngestionError(
            "Invalid GitHub URL. Use HTTPS format: https://github.com/<owner>/<repository>"
        )

    owner, repo = m.group(1), m.group(2)
    if owner in (".", "..") or repo in (".", ".."):
        raise ProjectIngestionError("Invalid GitHub owner or repository name.")

    canonical_url = f"https://github.com/{owner}/{repo}.git"
    safe_branch = (branch or "").strip() or None
    if safe_branch and not re.match(r"^[A-Za-z0-9._/][A-Za-z0-9._/\-]{0,119}$", safe_branch):
        raise ProjectIngestionError("Invalid branch or tag name.")

    token = ((access_token or "").strip() or (settings.github_token or "").strip()) or None
    if token and ("\n" in token or "\r" in token or "\x00" in token):
        raise ProjectIngestionError("Invalid GitHub access token format.")

    with tempfile.TemporaryDirectory(prefix="cognivex_gh_") as tmpdir:
        repo_dir = Path(tmpdir) / repo
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
        extra_secrets: List[str] = []

        cmd = [
            "git",
            "-c", "credential.helper=",
            "-c", "credential.interactive=never",
        ]
        if token:
            # Pass auth header strictly via Git 2.31+ in-memory env config so zero plaintext
            # credential files touch Windows NTFS and zero secrets appear in argv.
            basic_auth = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
            extra_secrets.append(basic_auth)
            env["GIT_CONFIG_COUNT"] = "1"
            env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
            env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {basic_auth}"

        cmd.extend(["clone", "--depth", "1", "--single-branch"])
        if safe_branch:
            cmd.extend(["--branch", safe_branch])
        cmd.extend([canonical_url, str(repo_dir)])

        clone_timeout = 180 if max_files > MAX_PROJECT_FILES else 90
        try:
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=clone_timeout, env=env)
            except subprocess.TimeoutExpired as exc:
                raise ProjectIngestionError(f"GitHub clone timed out after {clone_timeout} seconds.") from exc
            except OSError as exc:
                raise ProjectIngestionError(
                    _sanitize_token_text(f"Git executable unavailable: {exc}", token, extra_secrets)
                ) from exc

            if proc.returncode != 0:
                err_msg = _sanitize_token_text((proc.stderr or proc.stdout or "Clone failed").strip(), token, extra_secrets)
                err_msg = re.sub(r"Cloning into '[^']+'\.\.\.\s*", "", err_msg).strip()
                logger.warning("GitHub clone failed for %s/%s: %s", owner, repo, err_msg)
                raise ProjectIngestionError(f"Failed to clone GitHub repository: {err_msg}")
        finally:
            env.pop("GIT_CONFIG_VALUE_0", None)
            env.pop("GIT_CONFIG_KEY_0", None)
            env.pop("GIT_CONFIG_COUNT", None)

        # Capture actual resolved branch and commit SHA for provenance
        br_proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        sha_proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        resolved_branch = br_proc.stdout.strip() if br_proc.returncode == 0 else safe_branch
        resolved_commit = sha_proc.stdout.strip() if sha_proc.returncode == 0 else None

        return discover_and_ingest_project(
            db=db,
            root_dir=repo_dir,
            settings=settings,
            origin="github",
            repo_url=f"https://github.com/{owner}/{repo}",
            branch=resolved_branch,
            commit=resolved_commit,
            explicit_system=explicit_system,
            max_files=max_files,
            cancel_event=cancel_event,
            progress_cb=progress_cb,
        )
