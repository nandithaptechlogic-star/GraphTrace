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

    # Compute stable content hash, bounded source snippets, and COPYBOOK references.
    raw_lines = raw_text.splitlines()
    parsed["sha256"] = hashlib.sha256(raw_text.encode("utf-8", errors="replace")).hexdigest()[:16]

    def _slice_snippet(start_ln: Optional[int], end_ln: Optional[int] = None, max_lines: int = 8) -> Optional[str]:
        if not start_ln or start_ln < 1 or start_ln > len(raw_lines):
            return None
        stop_ln = min(len(raw_lines), end_ln or start_ln, start_ln + max_lines - 1)
        return "\n".join(raw_lines[start_ln - 1 : stop_ln]) or None

    parsed["programSnippet"] = "\n".join(raw_lines[:10]) if raw_lines else None
    for sec in parsed.get("sections") or []:
        if not sec.get("snippet"):
            sec["snippet"] = _slice_snippet(sec.get("startLine"), sec.get("endLine"))
    for para in parsed.get("paragraphs") or []:
        if not para.get("snippet"):
            para["snippet"] = _slice_snippet(para.get("startLine"), para.get("endLine"))
    for var in parsed.get("variables") or []:
        if not var.get("snippet") and (var.get("sourceFile") or source_path.name) == source_path.name:
            var["snippet"] = _slice_snippet(var.get("startLine"), var.get("startLine"), max_lines=2)
    for rule in parsed.get("businessRules") or []:
        if not rule.get("snippet"):
            rule["snippet"] = _slice_snippet(rule.get("startLine"), rule.get("endLine"), max_lines=6)

    copybooks = []
    seen_cb = set()
    extra_constructs = list(parsed.get("unsupportedConstructs") or [])
    seen_diag = {(c.get("kind"), c.get("line")) for c in extra_constructs}

    for idx, ln in enumerate(raw_lines, 1):
        if len(ln) >= 7 and ln[6] in ("*", "/"):
            continue
        code_ln = ln[6:72] if fmt == "FIXED" and len(ln) > 6 else ln
        upper_ln = code_ln.upper()

        m = re.search(r"""\bCOPY\s+['"]?([A-Za-z0-9\-_]+?)(?:\.cpy)?['"]?(?:\s|\.|$)""", code_ln, flags=re.IGNORECASE)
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
                        "replacing": "REPLACING" in upper_ln,
                        "snippet": ln.rstrip(),
                    }
                )

        if re.search(r"\bEXEC\s+CICS\b", upper_ln) and ("EXEC_CICS", idx) not in seen_diag:
            seen_diag.add(("EXEC_CICS", idx))
            extra_constructs.append(
                {
                    "kind": "EXEC_CICS",
                    "line": idx,
                    "evidence": code_ln.strip()[:100],
                    "reason": "Embedded EXEC CICS transaction/control block is outside ProLeap static dependency extraction.",
                }
            )
        elif re.search(r"\bEXEC\s+SQLIMS\b", upper_ln) and ("EXEC_SQLIMS", idx) not in seen_diag:
            seen_diag.add(("EXEC_SQLIMS", idx))
            extra_constructs.append(
                {
                    "kind": "EXEC_SQLIMS",
                    "line": idx,
                    "evidence": code_ln.strip()[:100],
                    "reason": "Embedded IMS DL/I EXEC SQLIMS block is outside ProLeap/ANSI SQL extraction.",
                }
            )
        if re.search(r"\bALTER\s+[A-Z0-9\-]+\s+TO\s+(?:PROCEED\s+TO\s+)?[A-Z0-9\-]+", upper_ln) and ("ALTER_STATEMENT", idx) not in seen_diag:
            seen_diag.add(("ALTER_STATEMENT", idx))
            extra_constructs.append(
                {
                    "kind": "ALTER_STATEMENT",
                    "line": idx,
                    "evidence": code_ln.strip()[:100],
                    "reason": "Dynamic COBOL ALTER control-flow modification cannot be statically guaranteed.",
                }
            )
        if re.search(r"\bGO\s+TO\b.*\bDEPENDING\s+ON\b", upper_ln) and ("GOTO_DEPENDING", idx) not in seen_diag:
            seen_diag.add(("GOTO_DEPENDING", idx))
            extra_constructs.append(
                {
                    "kind": "GOTO_DEPENDING",
                    "line": idx,
                    "evidence": code_ln.strip()[:100],
                    "reason": "Computed GO TO ... DEPENDING ON branch target depends on runtime index value.",
                }
            )

    parsed["copybooks"] = copybooks
    parsed["unsupportedConstructs"] = extra_constructs
    return parsed
