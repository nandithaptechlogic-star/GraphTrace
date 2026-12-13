"""Deterministic AST and structural code parsers for Python, JS/TS, Rust, and project manifests.

Every extracted entity and relationship carries verified file and line provenance.
Languages without a real parser here are explicitly left unsupported rather than fabricated.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path, PurePosixPath
import re
import tomllib
from typing import Any, Dict, List, Optional, Tuple

PYTHON_EXTENSIONS = {".py"}
JS_TS_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
HTML_EXTENSIONS = {".html", ".htm"}
RUST_EXTENSIONS = {".rs"}
MANIFEST_NAMES = {"Cargo.toml", "package.json"}

CODE_PARSER_EXTENSIONS = PYTHON_EXTENSIONS | JS_TS_EXTENSIONS | HTML_EXTENSIONS | RUST_EXTENSIONS

SQL_TABLE_SELECT_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
SQL_TABLE_WRITE_RE = re.compile(
    r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
ROUTE_DECORATOR_NAMES = {"get", "post", "put", "delete", "patch", "websocket", "route", "api_route"}


def _slice_snippet(lines: List[str], start_line: int, end_line: int, max_lines: int = 16) -> str:
    s = max(1, int(start_line or 1))
    e = min(len(lines), max(s, int(end_line or s)))
    if e - s + 1 > max_lines:
        e = s + max_lines - 1
    return "\n".join(lines[s - 1 : e])


def _module_name_from_rel(rel_path: str) -> str:
    posix = PurePosixPath(rel_path.replace("\\", "/"))
    stem_parts = list(posix.with_suffix("").parts)
    if stem_parts and stem_parts[-1] == "__init__":
        stem_parts = stem_parts[:-1]
    return ".".join(stem_parts) if stem_parts else posix.name


def _attr_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _attr_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _extract_route_decorator(dec: ast.AST) -> Optional[Tuple[str, str]]:
    if not isinstance(dec, ast.Call):
        return None
    full_name = _attr_name(dec.func)
    tail = full_name.split(".")[-1].lower() if full_name else ""
    if tail not in ROUTE_DECORATOR_NAMES:
        return None
    if not dec.args:
        return None
    first = dec.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith("/"):
        method = tail.upper() if tail not in ("route", "api_route") else "HTTP"
        return method, first.value
    return None


def parse_python_file(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    rel = (relative_path or file_path.name).replace("\\", "/")
    try:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"file": rel, "language": "Python", "status": "error", "error": str(exc)}

    lines = raw.splitlines()
    try:
        tree = ast.parse(raw, filename=rel)
    except SyntaxError as exc:
        return {
            "file": rel,
            "language": "Python",
            "status": "error",
            "error": f"Python SyntaxError at line {exc.lineno or 1}: {exc.msg}",
        }

    mod_name = _module_name_from_rel(rel)
    is_test = bool(
        re.search(r"(^|/)tests?/", rel.lower())
        or Path(rel).name.lower().startswith("test_")
        or Path(rel).name.lower().endswith("_test.py")
    )

    imports: List[Dict[str, Any]] = []
    classes: List[Dict[str, Any]] = []
    functions: List[Dict[str, Any]] = []
    endpoints: List[Dict[str, Any]] = []
    variables: List[Dict[str, Any]] = []
    sql_refs: List[Dict[str, Any]] = []
    is_entry_point = False

    def _collect_calls_and_sql(body_nodes: List[ast.AST]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        fn_calls: List[Dict[str, Any]] = []
        fn_sql: List[Dict[str, Any]] = []
        seen_calls = set()
        seen_sql = set()
        for sub in body_nodes:
            for node in ast.walk(sub):
                if isinstance(node, ast.Call):
                    cname = _attr_name(node.func)
                    if cname:
                        short = cname.split(".")[-1]
                        key = (short, getattr(node, "lineno", 1))
                        if key not in seen_calls:
                            seen_calls.add(key)
                            fn_calls.append({"target": short, "fullTarget": cname, "line": getattr(node, "lineno", 1)})
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    txt = node.value
                    if len(txt) < 12 or not any(kw in txt.upper() for kw in ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE")):
                        continue
                    ln = getattr(node, "lineno", 1)
                    for m in SQL_TABLE_SELECT_RE.finditer(txt):
                        tname = m.group(1).upper()
                        if tname not in ("SELECT", "WHERE", "VALUES", "SET") and ("READS", tname) not in seen_sql:
                            seen_sql.add(("READS", tname))
                            fn_sql.append({"operation": "READS", "table": tname, "line": ln})
                    for m in SQL_TABLE_WRITE_RE.finditer(txt):
                        tname = m.group(1).upper()
                        if ("WRITES", tname) not in seen_sql:
                            seen_sql.add(("WRITES", tname))
                            fn_sql.append({"operation": "WRITES", "table": tname, "line": ln})
        return fn_calls, fn_sql

    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                imports.append({"module": alias.name, "level": 0, "line": stmt.lineno, "kind": "import"})
        elif isinstance(stmt, ast.ImportFrom):
            imports.append(
                {
                    "module": stmt.module or "",
                    "level": stmt.level or 0,
                    "names": [a.name for a in stmt.names],
                    "line": stmt.lineno,
                    "kind": "from",
                }
            )
        elif isinstance(stmt, ast.ClassDef):
            end_ln = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
            bases = [_attr_name(b) for b in stmt.bases if _attr_name(b)]
            classes.append(
                {
                    "name": stmt.name,
                    "bases": bases,
                    "startLine": stmt.lineno,
                    "endLine": end_ln,
                    "snippet": _slice_snippet(lines, stmt.lineno, end_ln),
                }
            )
            for item in stmt.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_end = getattr(item, "end_lineno", item.lineno) or item.lineno
                    m_calls, m_sql = _collect_calls_and_sql(item.body)
                    fn_qual = f"{stmt.name}.{item.name}"
                    functions.append(
                        {
                            "name": item.name,
                            "qualifiedName": fn_qual,
                            "className": stmt.name,
                            "isAsync": isinstance(item, ast.AsyncFunctionDef),
                            "params": [a.arg for a in item.args.args],
                            "startLine": item.lineno,
                            "endLine": m_end,
                            "snippet": _slice_snippet(lines, item.lineno, m_end),
                            "calls": m_calls,
                            "sqlOps": m_sql,
                        }
                    )
                    sql_refs.extend([{**op, "function": fn_qual} for op in m_sql])
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_ln = getattr(stmt, "end_lineno", stmt.lineno) or stmt.lineno
            fn_calls, fn_sql = _collect_calls_and_sql(stmt.body)
            fn_routes: List[Dict[str, Any]] = []
            for dec in stmt.decorator_list:
                rt = _extract_route_decorator(dec)
                if rt:
                    fn_routes.append({"method": rt[0], "path": rt[1], "line": getattr(dec, "lineno", stmt.lineno)})
                    endpoints.append({"method": rt[0], "path": rt[1], "handler": stmt.name, "line": getattr(dec, "lineno", stmt.lineno)})
            functions.append(
                {
                    "name": stmt.name,
                    "qualifiedName": stmt.name,
                    "className": None,
                    "isAsync": isinstance(stmt, ast.AsyncFunctionDef),
                    "params": [a.arg for a in stmt.args.args],
                    "startLine": stmt.lineno,
                    "endLine": end_ln,
                    "snippet": _slice_snippet(lines, stmt.lineno, end_ln),
                    "calls": fn_calls,
                    "sqlOps": fn_sql,
                    "routes": fn_routes,
                }
            )
            sql_refs.extend([{**op, "function": stmt.name} for op in fn_sql])
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for tgt in targets:
                if isinstance(tgt, ast.Name) and tgt.id.isupper() and len(tgt.id) > 1:
                    variables.append({"name": tgt.id, "startLine": stmt.lineno})
        elif isinstance(stmt, ast.If):
            try:
                cond_src = ast.unparse(stmt.test)
                if "__name__" in cond_src and "__main__" in cond_src:
                    is_entry_point = True
            except Exception:
                pass

    return {
        "file": rel,
        "moduleName": mod_name,
        "language": "Python",
        "extractionMethod": "python-stdlib-ast",
        "status": "ok",
        "startLine": 1,
        "endLine": max(1, len(lines)),
        "isEntryPoint": is_entry_point or any(e["path"] for e in endpoints),
        "isTest": is_test,
        "snippet": _slice_snippet(lines, 1, min(18, len(lines))),
        "imports": imports,
        "classes": classes,
        "functions": functions,
        "endpoints": endpoints,
        "variables": variables[:40],
        "sqlRefs": sql_refs,
    }


JS_IMPORT_RE = re.compile(r"""(?:import\s+(?:.+?\s+from\s+)?|require\s*\(\s*)['"]([^'"]+)['"]""")
JS_CLASS_RE = re.compile(r"^\s*(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)\b")
JS_FN_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)"
)
JS_ARROW_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>"
)
JS_ROUTE_RE = re.compile(r"""\b(?:app|router)\.(get|post|put|delete|patch)\s*\(\s*['"](/[^'"]*)['"]""", re.IGNORECASE)
JS_FETCH_RE = re.compile(r"""\bfetch\s*\(\s*[`'"](/[^`'"\?]+)|axios\.(?:get|post|put|delete|patch)\s*\(\s*[`'"](/[^`'"\?]+)""", re.IGNORECASE)


def _scan_js_ts_lines(rel: str, lines: List[str], language: str, line_offset: int = 0) -> Dict[str, Any]:
    imports: List[Dict[str, Any]] = []
    classes: List[Dict[str, Any]] = []
    functions: List[Dict[str, Any]] = []
    endpoints: List[Dict[str, Any]] = []
    api_calls: List[Dict[str, Any]] = []
    seen_fn = set()
    seen_cls = set()

    for idx, line in enumerate(lines, start=1 + line_offset):
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue
        for m in JS_IMPORT_RE.finditer(line):
            imports.append({"module": m.group(1), "line": idx, "kind": "import"})
        mc = JS_CLASS_RE.match(line)
        if mc and mc.group(1) not in seen_cls:
            seen_cls.add(mc.group(1))
            classes.append(
                {
                    "name": mc.group(1),
                    "bases": [],
                    "startLine": idx,
                    "endLine": idx,
                    "snippet": line.rstrip(),
                }
            )
        mf = JS_FN_RE.match(line) or JS_ARROW_RE.match(line)
        if mf and mf.group(1) not in seen_fn:
            fname = mf.group(1)
            seen_fn.add(fname)
            params = [p.strip() for p in (mf.group(2).split(",") if len(mf.groups()) > 1 and mf.group(2) else []) if p.strip()]
            functions.append(
                {
                    "name": fname,
                    "qualifiedName": fname,
                    "className": None,
                    "isAsync": "async " in line,
                    "params": params,
                    "startLine": idx,
                    "endLine": idx,
                    "snippet": line.rstrip(),
                    "calls": [],
                }
            )
        mr = JS_ROUTE_RE.search(line)
        if mr:
            endpoints.append({"method": mr.group(1).upper(), "path": mr.group(2), "handler": f"{mr.group(1).upper()} {mr.group(2)}", "line": idx})
        for mfetch in JS_FETCH_RE.finditer(line):
            api_path = mfetch.group(1) or mfetch.group(2)
            if api_path:
                api_calls.append({"path": api_path, "line": idx})

    is_test = bool(re.search(r"(\.test\.|\.spec\.|__tests__|/tests?/)", rel.lower()))
    return {
        "file": rel,
        "moduleName": _module_name_from_rel(rel),
        "language": language,
        "extractionMethod": "cognivex-jsts-structural:1.0",
        "status": "ok",
        "startLine": 1,
        "endLine": max(1, len(lines) + line_offset),
        "isEntryPoint": len(endpoints) > 0 or Path(rel).name.lower() in ("index.ts", "index.tsx", "main.ts", "main.tsx", "app.tsx", "server.js", "index.html"),
        "isTest": is_test,
        "snippet": _slice_snippet(lines, 1, min(18, len(lines))),
        "imports": imports,
        "classes": classes,
        "functions": functions,
        "endpoints": endpoints,
        "apiCalls": api_calls,
        "variables": [],
        "sqlRefs": [],
    }


def parse_js_ts_html_file(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    rel = (relative_path or file_path.name).replace("\\", "/")
    ext = file_path.suffix.lower()
    try:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"file": rel, "language": "JS/TS", "status": "error", "error": str(exc)}

    lines = raw.splitlines()
    if ext in HTML_EXTENSIONS:
        # Extract inline <script> blocks with exact file line offsets
        script_blocks = list(re.finditer(r"<script\b[^>]*>(.*?)</script>", raw, re.IGNORECASE | re.DOTALL))
        merged: Dict[str, Any] = _scan_js_ts_lines(rel, [], "HTML/JS", 0)
        merged["endLine"] = max(1, len(lines))
        merged["snippet"] = _slice_snippet(lines, 1, min(18, len(lines)))
        for blk in script_blocks:
            before = raw[: blk.start(1)]
            start_ln = before.count("\n")
            part = _scan_js_ts_lines(rel, blk.group(1).splitlines(), "HTML/JS", line_offset=start_ln)
            merged["imports"].extend(part["imports"])
            merged["classes"].extend(part["classes"])
            merged["functions"].extend(part["functions"])
            merged["endpoints"].extend(part["endpoints"])
            merged["apiCalls"].extend(part["apiCalls"])
        return merged

    lang = "TypeScript" if ext in (".ts", ".tsx") else "JavaScript"
    return _scan_js_ts_lines(rel, lines, lang, 0)


RUST_USE_RE = re.compile(r"^\s*(?:pub\s+)?use\s+([^;{]+)")
RUST_MOD_RE = re.compile(r"^\s*(?:pub\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;")
RUST_STRUCT_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)")
RUST_FN_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\s*\(([^)]*)\)")


def parse_rust_file(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    rel = (relative_path or file_path.name).replace("\\", "/")
    try:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"file": rel, "language": "Rust", "status": "error", "error": str(exc)}

    lines = raw.splitlines()
    imports: List[Dict[str, Any]] = []
    classes: List[Dict[str, Any]] = []
    functions: List[Dict[str, Any]] = []
    is_entry = False

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("//"):
            continue
        mu = RUST_USE_RE.match(line)
        if mu:
            imports.append({"module": mu.group(1).strip(), "line": idx, "kind": "use"})
        mm = RUST_MOD_RE.match(line)
        if mm:
            imports.append({"module": f"mod::{mm.group(1)}", "line": idx, "kind": "mod"})
        ms = RUST_STRUCT_RE.match(line)
        if ms:
            classes.append({"name": ms.group(1), "bases": [], "startLine": idx, "endLine": idx, "snippet": line.rstrip()})
        mf = RUST_FN_RE.match(line)
        if mf:
            fname = mf.group(1)
            if fname == "main":
                is_entry = True
            params = [p.strip().split(":")[0].strip() for p in mf.group(2).split(",") if p.strip()]
            functions.append(
                {
                    "name": fname,
                    "qualifiedName": fname,
                    "className": None,
                    "isAsync": "async fn" in line,
                    "params": params,
                    "startLine": idx,
                    "endLine": idx,
                    "snippet": line.rstrip(),
                    "calls": [],
                }
            )

    is_test = bool(re.search(r"(^|/)tests?/", rel.lower()) or rel.lower().endswith("_test.rs"))
    return {
        "file": rel,
        "moduleName": _module_name_from_rel(rel),
        "language": "Rust",
        "extractionMethod": "cognivex-rust-structural:1.0",
        "status": "ok",
        "startLine": 1,
        "endLine": max(1, len(lines)),
        "isEntryPoint": is_entry or Path(rel).name in ("main.rs", "lib.rs"),
        "isTest": is_test,
        "snippet": _slice_snippet(lines, 1, min(18, len(lines))),
        "imports": imports,
        "classes": classes,
        "functions": functions,
        "endpoints": [],
        "apiCalls": [],
        "variables": [],
        "sqlRefs": [],
    }


def parse_manifest_file(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    rel = (relative_path or file_path.name).replace("\\", "/")
    name = file_path.name
    try:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"file": rel, "language": "Manifest", "status": "error", "error": str(exc)}

    lines = raw.splitlines()
    imports: List[Dict[str, Any]] = []
    mod_name = _module_name_from_rel(rel)

    if name == "Cargo.toml":
        try:
            data = tomllib.loads(raw)
        except Exception as exc:
            return {"file": rel, "language": "CargoManifest", "status": "error", "error": str(exc)}
        pkg = data.get("package", {}) if isinstance(data, dict) else {}
        if pkg.get("name"):
            mod_name = str(pkg["name"])
        for dep_name, dep_val in (data.get("dependencies") or {}).items():
            if isinstance(dep_val, dict) and dep_val.get("path"):
                imports.append({"module": str(dep_val["path"]), "depName": dep_name, "line": 1, "kind": "cargo_path"})
        for member in (data.get("workspace", {}) or {}).get("members", []) or []:
            imports.append({"module": str(member), "line": 1, "kind": "cargo_workspace"})
        lang = "CargoManifest"
    else:
        try:
            data = json.loads(raw)
        except Exception as exc:
            return {"file": rel, "language": "NpmManifest", "status": "error", "error": str(exc)}
        if isinstance(data, dict) and data.get("name"):
            mod_name = str(data["name"])
        if isinstance(data, dict) and data.get("main"):
            imports.append({"module": str(data["main"]), "line": 1, "kind": "npm_main"})
        lang = "NpmManifest"

    return {
        "file": rel,
        "moduleName": mod_name,
        "language": lang,
        "extractionMethod": "cognivex-manifest:1.0",
        "status": "ok",
        "startLine": 1,
        "endLine": max(1, len(lines)),
        "isEntryPoint": False,
        "isTest": False,
        "snippet": _slice_snippet(lines, 1, min(18, len(lines))),
        "imports": imports,
        "classes": [],
        "functions": [],
        "endpoints": [],
        "apiCalls": [],
        "variables": [],
        "sqlRefs": [],
    }


def parse_code_artifact(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    if file_path.name in MANIFEST_NAMES:
        return parse_manifest_file(file_path, relative_path)
    ext = file_path.suffix.lower()
    if ext in PYTHON_EXTENSIONS:
        return parse_python_file(file_path, relative_path)
    if ext in JS_TS_EXTENSIONS or ext in HTML_EXTENSIONS:
        return parse_js_ts_html_file(file_path, relative_path)
    if ext in RUST_EXTENSIONS:
        return parse_rust_file(file_path, relative_path)
    return {"file": relative_path or file_path.name, "status": "skipped", "error": f"Unsupported extension '{ext}'"}
