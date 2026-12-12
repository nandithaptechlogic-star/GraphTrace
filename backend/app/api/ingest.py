"""API endpoints for COBOL source ingestion (file upload and sample corpus)."""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile

from app.config import Settings, get_settings
from app.db.neo4j_client import Neo4jManager
from app.db.schema import ensure_schema
from app.ingestion.graph_ingestor import ingest_directory, ingest_parsed_program
from app.ingestion.parser_service import (
    ALLOWED_COBOL_EXTENSIONS,
    COBOL_PROGRAM_EXTENSIONS,
    CobolValidationError,
    parse_cobol_program,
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


@router.post("/samples", dependencies=[Depends(verify_ingest_key)])
def ingest_bundled_samples(
    system_name: Optional[str] = Form(default=None),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    samples_dir = Path(__file__).resolve().parent.parent.parent.parent / "samples"
    return ingest_directory(db, samples_dir, settings=settings, explicit_system=system_name)


@router.post("/files", dependencies=[Depends(verify_ingest_key)])
async def ingest_uploaded_files(
    files: List[UploadFile] = File(...),
    system_name: Optional[str] = Form(default=None),
    settings: Settings = Depends(get_settings),
    db: Neo4jManager = Depends(get_db_manager),
):
    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one COBOL file (.cbl, .cob, .cpy).")

    ensure_schema(db)
    results = []
    with tempfile.TemporaryDirectory(prefix="cognivex_ingest_") as tmpdir:
        tmp_path = Path(tmpdir)
        saved_programs: List[Path] = []

        for upload in files:
            safe_name = Path(upload.filename or "").name
            ext = Path(safe_name).suffix.lower()
            if ext not in ALLOWED_COBOL_EXTENSIONS:
                results.append(
                    {
                        "file": safe_name or "unnamed",
                        "status": "error",
                        "error": f"Unsupported file extension '{ext}'. Allowed: .cbl, .cob, .cpy",
                    }
                )
                continue
            raw = await upload.read()
            if len(raw) == 0:
                results.append({"file": safe_name, "status": "error", "error": "Uploaded file is empty."})
                continue
            if len(raw) > settings.cobol_max_file_bytes:
                results.append(
                    {
                        "file": safe_name,
                        "status": "error",
                        "error": f"File exceeds max size of {settings.cobol_max_file_bytes} bytes.",
                    }
                )
                continue

            dest = tmp_path / safe_name
            dest.write_bytes(raw)
            if ext in COBOL_PROGRAM_EXTENSIONS:
                saved_programs.append(dest)

        if not saved_programs and not results:
            raise HTTPException(
                status_code=400,
                detail="Only copybooks (.cpy) were uploaded; include at least one .cbl or .cob program.",
            )

        for prog_path in saved_programs:
            try:
                parsed = parse_cobol_program(prog_path, copybook_dir=tmp_path, settings=settings)
                results.append(ingest_parsed_program(db, parsed, explicit_system=system_name))
            except CobolValidationError as exc:
                results.append({"file": prog_path.name, "status": "error", "error": str(exc)})

    succeeded = sum(1 for r in results if r["status"] == "ok")
    return {
        "processed": len(results),
        "succeeded": succeeded,
        "failed": len(results) - succeeded,
        "results": results,
    }
