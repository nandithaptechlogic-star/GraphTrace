"""COBOL source validation and ProLeap AST parser integration."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import Settings

ALLOWED_COBOL_EXTENSIONS = {".cbl", ".cob", ".cpy"}
ALLOWED_SQL_EXTENSIONS = {".sql", ".ddl"}
ALLOWED_UPLOAD_EXTENSIONS = ALLOWED_COBOL_EXTENSIONS | ALLOWED_SQL_EXTENSIONS
COBOL_PROGRAM_EXTENSIONS = {".cbl", ".cob"}


class CobolValidationError(ValueError):
    """Raised when uploaded or referenced COBOL input fails validation."""


def validate_source_file(file_path: Path, max_bytes: int) -> None:
    if not file_path.exists() or not file_path.is_file():
        raise CobolValidationError(f"File does not exist: {file_path.name}")
    ext = file_path.suffix.lower()
    if ext not in ALLOWED_COBOL_EXTENSIONS:
        raise CobolValidationError(
            f"Unsupported extension '{ext}' for {file_path.name}. Expected .cbl, .cob, or .cpy."
        )
    size = file_path.stat().st_size
    if size == 0:
        raise CobolValidationError(f"File {file_path.name} is empty.")
    if size > max_bytes:
        raise CobolValidationError(
            f"File {file_path.name} exceeds limit ({size} > {max_bytes} bytes)."
        )


def detect_source_format(content: str) -> str:
    """Heuristically distinguish FIXED vs TANDEM/FREE format for ProLeap.

    Fixed-format COBOL uses columns 1-6 for sequence numbers and column 7 for
    '*', '/', '-', or space indicators.
    """
    lines = [ln for ln in content.splitlines() if ln.strip()]
    if not lines:
        return "FIXED"
    fixed_hits = 0
    for ln in lines[:30]:
        if len(ln) >= 7 and (ln[:6].isdigit() or ln[:6].isspace()) and ln[6] in (" ", "*", "/", "-", "D", "d"):
            fixed_hits += 1
    return "FIXED" if fixed_hits >= max(1, len(lines[:30]) // 3) else "TANDEM"


def parse_cobol_program(
    source_path: Path,
    copybook_dir: Optional[Path],
    settings: Settings,
    extra_copybook_dirs: Optional[List[Path]] = None,
) -> Dict[str, Any]:
    """Invoke the ProLeap AST exporter JAR and return normalized parse JSON."""
    validate_source_file(source_path, settings.cobol_max_file_bytes)
    jar_path = settings.resolved_parser_jar
    if not jar_path.exists():
        raise RuntimeError(
            f"COBOL parser JAR missing at {jar_path}. Build it with Maven in parser/."
        )

    raw_text = source_path.read_text(encoding="utf-8", errors="replace")
    fmt = detect_source_format(raw_text)

    cmd: List[str] = [
        "java",
        "-jar",
        str(jar_path),
        "--file",
        str(source_path),
        "--format",
        fmt,
    ]
    if copybook_dir is not None and copybook_dir.exists():
        cmd.extend(["--copybook-dir", str(copybook_dir)])
    for extra in extra_copybook_dirs or []:
        if extra.exists() and extra != copybook_dir:
            cmd.extend(["--copybook-dir", str(extra)])

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
            env=os.environ.copy(),
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "error",
            "file": source_path.name,
            "parser": "proleap-cobol-parser:2.4.0",
            "error": f"Parser timed out after {exc.timeout}s",
        }
    except OSError as exc:
        raise RuntimeError(f"Failed to launch Java COBOL parser: {exc}") from exc

    stdout = (proc.stdout or "").strip()
    if not stdout:
        return {
            "status": "error",
            "file": source_path.name,
            "parser": "proleap-cobol-parser:2.4.0",
            "error": (proc.stderr or "Parser produced no output.").strip(),
        }

    try:
        parsed = json.loads(stdout)
    except json.JSONDecodeError:
        return {
            "status": "error",
            "file": source_path.name,
            "parser": "proleap-cobol-parser:2.4.0",
            "error": f"Malformed parser JSON output: {stdout[:200]}",
        }

    # Compute stable content hash and extract COPYBOOK references with line numbers.
    parsed["sha256"] = hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest()[:16]
    copybooks = []
    seen_cb = set()
    for idx, ln in enumerate(raw_text.splitlines(), 1):
        if len(ln) >= 7 and ln[6] in ("*", "/"):
            continue
        m = re.search(r"\bCOPY\s+([A-Za-z0-9\-_]+)", ln, flags=re.IGNORECASE)
        if m:
            cb_name = m.group(1).upper()
            if cb_name not in seen_cb:
                seen_cb.add(cb_name)
                copybooks.append(
                    {
                        "id": f"copybook:{cb_name}",
                        "name": cb_name,
                        "sourceFile": f"{cb_name}.cpy",
                        "startLine": idx,
                    }
                )
    parsed["copybooks"] = copybooks
    return parsed
