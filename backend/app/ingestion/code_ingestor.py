"""Idempotent Neo4j ingestion for multi-language parsed code projects with strict project isolation."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Tuple

from app.db.neo4j_client import Neo4jManager
from app.graph.queries import invalidate_graph_cache


def _resolve_import_module(
    src_file: str,
    imp: Dict[str, Any],
    mod_by_name: Dict[str, str],
    mod_by_file: Dict[str, str],
    mod_by_suffix: Dict[str, List[str]],
) -> Optional[str]:
    """Resolve import specifiers ONLY against verified modules inside the same project."""
    raw = str(imp.get("module") or "").strip()
    kind = str(imp.get("kind") or "")

    # 1. JS/TS/Cargo relative path
    if raw.startswith(".") or "/" in raw:
        clean = raw.lstrip("./")
        src_dir = PurePosixPath(src_file).parent
        try:
            joined = str(PurePosixPath((src_dir / raw).as_posix())).replace("\\", "/")
            # Normalize .. segments safely within PurePosixPath parts
            parts: List[str] = []
            for pt in PurePosixPath(joined).parts:
                if pt in ("", "."):
                    continue
                if pt == "..":
                    if parts:
                        parts.pop()
                else:
                    parts.append(pt)
            norm = "/".join(parts)
        except Exception:
            norm = clean

        for candidate in (
            norm,
            f"{norm}.ts",
            f"{norm}.tsx",
            f"{norm}.js",
            f"{norm}.jsx",
            f"{norm}.py",
            f"{norm}/index.ts",
            f"{norm}/index.tsx",
            f"{norm}/index.js",
            f"{norm}/mod.rs",
            f"{norm}/lib.rs",
            f"{norm}/__init__.py",
            f"{clean}/Cargo.toml",
        ):
            if candidate in mod_by_file:
                return mod_by_file[candidate]

    # 2. Rust mod::foo sibling check
    if kind == "mod" and raw.startswith("mod::"):
        sub = raw.split("::", 1)[1]
        src_dir = str(PurePosixPath(src_file).parent)
        prefix = f"{src_dir}/" if src_dir and src_dir != "." else ""
        for ext in (f"{prefix}{sub}.rs", f"{prefix}{sub}/mod.rs"):
            if ext in mod_by_file:
                return mod_by_file[ext]

    # 3. Dotted Python / Rust :: module matching
    dotted = raw.replace("::", ".").lstrip(".").split(" as ")[0].strip()
    if dotted.startswith("crate."):
        dotted = dotted[6:]
    if dotted in mod_by_name:
        return mod_by_name[dotted]

    # Try sub-prefixes (e.g. aegis_server.app.db -> app.db -> agent.db)
    segs = dotted.split(".")
    for idx in range(len(segs)):
        tail = ".".join(segs[idx:])
        if tail in mod_by_name:
            return mod_by_name[tail]
        if tail in mod_by_suffix and len(mod_by_suffix[tail]) == 1:
            return mod_by_suffix[tail][0]

    # Check explicit from X import Y where Y may be a submodule
    for name in imp.get("names") or []:
        sub_mod = f"{dotted}.{name}" if dotted else str(name)
        if sub_mod in mod_by_name:
            return mod_by_name[sub_mod]
    return None


def ingest_parsed_code_project(
    db: Neo4jManager,
    parsed_files: List[Dict[str, Any]],
    project_name: str,
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
    project_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Batch-ingest AST-verified Module/Class/Function/Endpoint/Variable entities under project_name."""
    proj = (project_name or "PROJECT").strip().upper()
    sys_id = f"sys:{proj}"
    meta = project_meta or {}
    ok_files = [p for p in parsed_files if p.get("status") == "ok"]
    if not ok_files:
        return {"project": proj, "modules": 0, "classes": 0, "functions": 0, "endpoints": 0}

    mod_rows: List[Dict[str, Any]] = []
    cls_rows: List[Dict[str, Any]] = []
    fn_rows: List[Dict[str, Any]] = []
    ep_rows: List[Dict[str, Any]] = []
    var_rows: List[Dict[str, Any]] = []
    api_call_rows: List[Dict[str, Any]] = []
    sql_op_rows: List[Dict[str, Any]] = []

    mod_by_name: Dict[str, str] = {}
    mod_by_file: Dict[str, str] = {}
    mod_by_suffix: Dict[str, List[str]] = {}
    ep_by_path: Dict[str, List[str]] = {}
    fn_id_by_file_qual: Dict[Tuple[str, str], str] = {}
    fn_ids_by_short: Dict[str, List[str]] = {}
    fn_mod_by_fid: Dict[str, str] = {}
    fn_by_mod_and_short: Dict[Tuple[str, str], List[str]] = {}

    for p in ok_files:
        rel = str(p["file"])
        mname = str(p.get("moduleName") or rel)
        mid = f"mod:{proj}:{rel}"
        mod_by_file[rel] = mid
        mod_by_name[mname] = mid
        last_seg = mname.split(".")[-1]
        mod_by_suffix.setdefault(last_seg, []).append(mid)

        mod_rows.append(
            {
                "id": mid,
                "name": mname,
                "shortName": Path(rel).name,
                "language": p.get("language"),
                "sourceFile": rel,
                "startLine": p.get("startLine") or 1,
                "endLine": p.get("endLine") or 1,
                "isEntryPoint": bool(p.get("isEntryPoint")),
                "isTest": bool(p.get("isTest")),
                "extractionMethod": p.get("extractionMethod"),
                "snippet": p.get("snippet"),
            }
        )

        cls_id_map: Dict[str, str] = {}
        for cls in p.get("classes") or []:
            cname = str(cls["name"])
            cid = f"cls:{proj}:{rel}:{cname}"
            cls_id_map[cname] = cid
            cls_rows.append(
                {
                    "id": cid,
                    "modId": mid,
                    "modName": mname,
                    "name": cname,
                    "bases": cls.get("bases") or [],
                    "sourceFile": rel,
                    "startLine": cls.get("startLine"),
                    "endLine": cls.get("endLine"),
                    "snippet": cls.get("snippet"),
                    "language": p.get("language"),
                    "extractionMethod": p.get("extractionMethod"),
                }
            )

        for fn in p.get("functions") or []:
            fqual = str(fn.get("qualifiedName") or fn["name"])
            fid = f"fn:{proj}:{rel}:{fqual}"
            parent_cid = cls_id_map.get(fn.get("className") or "")
            fn_id_by_file_qual[(rel, fqual)] = fid
            fn_ids_by_short.setdefault(str(fn["name"]), []).append(fid)
            fn_mod_by_fid[fid] = mid
            fn_by_mod_and_short.setdefault((mid, str(fn["name"])), []).append(fid)
            if fqual != str(fn["name"]):
                fn_by_mod_and_short.setdefault((mid, fqual), []).append(fid)

            fn_rows.append(
                {
                    "id": fid,
                    "modId": mid,
                    "modName": mname,
                    "parentId": parent_cid or mid,
                    "name": fqual,
                    "shortName": str(fn["name"]),
                    "isAsync": bool(fn.get("isAsync")),
                    "params": fn.get("params") or [],
                    "sourceFile": rel,
                    "startLine": fn.get("startLine"),
                    "endLine": fn.get("endLine"),
                    "snippet": fn.get("snippet"),
                    "language": p.get("language"),
                    "extractionMethod": p.get("extractionMethod"),
                }
            )
            for rt in fn.get("routes") or []:
                epid = f"ep:{proj}:{rt['method']}:{rt['path']}"
                ep_by_path.setdefault(rt["path"], []).append(epid)
                ep_rows.append(
                    {
                        "id": epid,
                        "fnId": fid,
                        "modId": mid,
                        "name": f"{rt['method']} {rt['path']}",
                        "method": rt["method"],
                        "path": rt["path"],
                        "sourceFile": rel,
                        "startLine": rt.get("line") or fn.get("startLine"),
                    }
                )

        # Standalone JS/TS route definitions (not nested inside Python function list)
        for ep in p.get("endpoints") or []:
            if not any(e["id"] == f"ep:{proj}:{ep['method']}:{ep['path']}" for e in ep_rows):
                epid = f"ep:{proj}:{ep['method']}:{ep['path']}"
                ep_by_path.setdefault(ep["path"], []).append(epid)
                ep_rows.append(
                    {
                        "id": epid,
                        "fnId": mid,
                        "modId": mid,
                        "name": f"{ep['method']} {ep['path']}",
                        "method": ep["method"],
                        "path": ep["path"],
                        "sourceFile": rel,
                        "startLine": ep.get("line"),
                    }
                )

        for v in p.get("variables") or []:
            var_rows.append(
                {
                    "id": f"var:{proj}:{rel}:{v['name']}",
                    "modId": mid,
                    "modName": mname,
                    "name": str(v["name"]),
                    "sourceFile": rel,
                    "startLine": v.get("startLine"),
                }
            )

        for ac in p.get("apiCalls") or []:
            api_call_rows.append({"modId": mid, "sourceFile": rel, "path": ac["path"], "line": ac.get("line")})

        for sop in p.get("sqlRefs") or []:
            fid = fn_id_by_file_qual.get((rel, sop.get("function") or ""), mid)
            sql_op_rows.append(
                {
                    "srcId": fid,
                    "tableName": str(sop["table"]).upper(),
                    "operation": sop["operation"],
                    "sourceFile": rel,
                    "startLine": sop.get("line"),
                }
            )

    # Resolve verified cross-module imports, test links, local calls, and frontend->backend URLs
    imp_rows: List[Dict[str, Any]] = []
    seen_imps = set()
    test_rows: List[Dict[str, Any]] = []
    call_rows: List[Dict[str, Any]] = []
    seen_calls = set()
    ep_call_rows: List[Dict[str, Any]] = []

    for p in ok_files:
        rel = str(p["file"])
        mid = mod_by_file[rel]
        is_test = bool(p.get("isTest"))
        file_fn_ids: Dict[str, str] = {}
        for fn in p.get("functions") or []:
            fqual = str(fn.get("qualifiedName") or fn["name"])
            fid = fn_id_by_file_qual[(rel, fqual)]
            file_fn_ids[fqual] = fid
            file_fn_ids.setdefault(str(fn["name"]), fid)
        imported_mods: set[str] = set()
        imported_symbol_map: Dict[str, List[str]] = {}
        imported_mod_aliases: Dict[str, str] = {}

        for imp in p.get("imports") or []:
            tgt_mid = _resolve_import_module(rel, imp, mod_by_name, mod_by_file, mod_by_suffix)
            if tgt_mid and tgt_mid != mid:
                key = (mid, tgt_mid)
                imported_mods.add(tgt_mid)
                if imp.get("alias"):
                    imported_mod_aliases[str(imp["alias"])] = tgt_mid
                for sym in imp.get("symbolAliases") or []:
                    orig_sym = str(sym.get("name") or "")
                    bound_alias = str(sym.get("alias") or orig_sym)
                    if orig_sym == "*" and bound_alias:
                        imported_mod_aliases[bound_alias] = tgt_mid
                    elif orig_sym and bound_alias:
                        for cand_fid in fn_by_mod_and_short.get((tgt_mid, orig_sym), []):
                            imported_symbol_map.setdefault(bound_alias, []).append(cand_fid)
                if imp.get("names") and not imp.get("symbolAliases"):
                    for sym_name in imp.get("names") or []:
                        if isinstance(sym_name, dict):
                            orig_sym = str(sym_name.get("name") or "")
                            bound_alias = str(sym_name.get("alias") or orig_sym)
                        else:
                            orig_sym = str(sym_name)
                            bound_alias = orig_sym
                        if orig_sym and bound_alias:
                            for cand_fid in fn_by_mod_and_short.get((tgt_mid, orig_sym), []):
                                imported_symbol_map.setdefault(bound_alias, []).append(cand_fid)
                if key not in seen_imps:
                    seen_imps.add(key)
                    imp_rows.append({"srcId": mid, "tgtId": tgt_mid, "sourceFile": rel, "startLine": imp.get("line")})
                    if is_test:
                        test_rows.append({"srcId": mid, "tgtId": tgt_mid, "sourceFile": rel, "startLine": imp.get("line")})

        # Resolve unambiguous function calls within same module or directly imported project symbols/modules
        for fn in p.get("functions") or []:
            src_fid = fn_id_by_file_qual[(rel, str(fn.get("qualifiedName") or fn["name"]))]
            for c in fn.get("calls") or []:
                short = str(c["target"])
                full_target = str(c.get("fullTarget") or short)
                tgt_fid: Optional[str] = None

                # 1. Explicit module-alias call e.g. `u.calc()` or `ns.MyClass.method()`
                if "." in full_target:
                    head, tail = full_target.split(".", 1)
                    aliased_mid = imported_mod_aliases.get(head)
                    if aliased_mid:
                        cands = fn_by_mod_and_short.get((aliased_mid, tail), []) or fn_by_mod_and_short.get((aliased_mid, short), [])
                        if len(cands) == 1:
                            tgt_fid = cands[0]

                # 2. Same-file qualified or short match (when not an explicit external alias call)
                if not tgt_fid and "." not in full_target:
                    tgt_fid = file_fn_ids.get(short)
                elif not tgt_fid:
                    tgt_fid = file_fn_ids.get(full_target)

                # 3. Direct imported symbol/alias binding (`from mod import x as alias`)
                if not tgt_fid and short in imported_symbol_map:
                    cands = list(dict.fromkeys(imported_symbol_map[short]))
                    if len(cands) == 1:
                        tgt_fid = cands[0]

                # 4. Bare module import fallback scoped strictly to imported_mods
                if not tgt_fid and imported_mods:
                    candidates = [
                        fid
                        for fid in fn_ids_by_short.get(short, [])
                        if fn_mod_by_fid.get(fid) in imported_mods
                    ]
                    if len(candidates) == 1:
                        tgt_fid = candidates[0]

                if tgt_fid and tgt_fid != src_fid and (src_fid, tgt_fid) not in seen_calls:
                    seen_calls.add((src_fid, tgt_fid))
                    call_rows.append({"srcId": src_fid, "tgtId": tgt_fid, "sourceFile": rel, "startLine": c.get("line")})

    for ac in api_call_rows:
        p_str = ac["path"]
        matches = ep_by_path.get(p_str, [])
        if not matches and "{" not in p_str:
            # Match parameterized route prefix only up to dynamic path segment if suffix stripped
            matches = [
                epid
                for rpath, epids in ep_by_path.items()
                if rpath.split("{")[0].rstrip("/") == p_str.rstrip("/") and len(p_str) > 3
                for epid in epids
            ]
        for epid in matches:
            ep_call_rows.append(
                {
                    "srcId": ac["modId"],
                    "epId": epid,
                    "sourceFile": ac["sourceFile"],
                    "startLine": ac.get("line"),
                }
            )

    with db.write_session() as session:
        with session.begin_transaction() as tx:
            tx.run(
                """
                MERGE (e:Enterprise {id: 'enterprise:default'})
                SET e.name = $ent_name, e.nodeType = 'Enterprise'
                MERGE (s:System {id: $sys_id})
                SET s.name = $proj, s.projectName = $proj, s.nodeType = 'System',
                    s.origin = $origin, s.repoUrl = $repo_url
                MERGE (e)-[:HAS_SYSTEM]->(s)
                """,
                ent_name=enterprise_name,
                sys_id=sys_id,
                proj=proj,
                origin=meta.get("origin"),
                repo_url=meta.get("repoUrl"),
            )

            tx.run(
                """
                MATCH (s:System {id: $sys_id})
                UNWIND $rows AS row
                MERGE (m:Module {id: row.id})
                SET m.name = row.name,
                    m.shortName = row.shortName,
                    m.programId = row.name,
                    m.systemName = $proj,
                    m.projectName = $proj,
                    m.language = row.language,
                    m.sourceFile = row.sourceFile,
                    m.startLine = row.startLine,
                    m.endLine = row.endLine,
                    m.isEntryPoint = row.isEntryPoint,
                    m.isTest = row.isTest,
                    m.extractionMethod = row.extractionMethod,
                    m.validationStatus = 'validated',
                    m.snippet = row.snippet,
                    m.nodeType = 'Module'
                MERGE (s)-[:CONTAINS]->(m)
                """,
                sys_id=sys_id,
                proj=proj,
                rows=mod_rows,
            )

            if cls_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (m:Module {id: row.modId})
                    MERGE (c:Class {id: row.id})
                    SET c.name = row.name,
                        c.programId = row.modName,
                        c.systemName = $proj,
                        c.projectName = $proj,
                        c.bases = row.bases,
                        c.sourceFile = row.sourceFile,
                        c.startLine = row.startLine,
                        c.endLine = row.endLine,
                        c.snippet = row.snippet,
                        c.language = row.language,
                        c.extractionMethod = row.extractionMethod,
                        c.nodeType = 'Class'
                    MERGE (m)-[:DEFINES {sourceFile: row.sourceFile, startLine: row.startLine}]->(c)
                    """,
                    proj=proj,
                    rows=cls_rows,
                )

            if fn_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (parent {id: row.parentId})
                    MERGE (f:Function {id: row.id})
                    SET f.name = row.name,
                        f.shortName = row.shortName,
                        f.programId = row.modName,
                        f.systemName = $proj,
                        f.projectName = $proj,
                        f.isAsync = row.isAsync,
                        f.params = row.params,
                        f.sourceFile = row.sourceFile,
                        f.startLine = row.startLine,
                        f.endLine = row.endLine,
                        f.snippet = row.snippet,
                        f.language = row.language,
                        f.extractionMethod = row.extractionMethod,
                        f.nodeType = 'Function'
                    MERGE (parent)-[:DEFINES {sourceFile: row.sourceFile, startLine: row.startLine}]->(f)
                    """,
                    proj=proj,
                    rows=fn_rows,
                )

            if ep_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (src {id: row.fnId})
                    MERGE (ep:Endpoint {id: row.id})
                    SET ep.name = row.name,
                        ep.method = row.method,
                        ep.path = row.path,
                        ep.systemName = $proj,
                        ep.projectName = $proj,
                        ep.sourceFile = row.sourceFile,
                        ep.startLine = row.startLine,
                        ep.nodeType = 'Endpoint'
                    MERGE (src)-[:EXPOSES {sourceFile: row.sourceFile, startLine: row.startLine}]->(ep)
                    """,
                    proj=proj,
                    rows=ep_rows,
                )

            if var_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (m:Module {id: row.modId})
                    MERGE (v:Variable {id: row.id})
                    SET v.name = row.name,
                        v.programId = row.modName,
                        v.systemName = $proj,
                        v.projectName = $proj,
                        v.sourceFile = row.sourceFile,
                        v.startLine = row.startLine,
                        v.nodeType = 'Variable'
                    MERGE (m)-[:DEFINES {sourceFile: row.sourceFile, startLine: row.startLine}]->(v)
                    """,
                    proj=proj,
                    rows=var_rows,
                )

            if imp_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (s:Module {id: row.srcId}), (t:Module {id: row.tgtId})
                    MERGE (s)-[r:IMPORTS]->(t)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine, r.relationshipOrigin = 'ast_import'
                    """,
                    rows=imp_rows,
                )

            if test_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (s:Module {id: row.srcId}), (t:Module {id: row.tgtId})
                    MERGE (s)-[r:TESTS]->(t)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine, r.relationshipOrigin = 'test_import'
                    """,
                    rows=test_rows,
                )

            if call_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (s:Function {id: row.srcId}), (t:Function {id: row.tgtId})
                    MERGE (s)-[r:CALLS]->(t)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine, r.relationshipOrigin = 'ast_call'
                    """,
                    rows=call_rows,
                )

            if ep_call_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (s:Module {id: row.srcId}), (ep:Endpoint {id: row.epId})
                    MERGE (s)-[r:CALLS]->(ep)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine, r.relationshipOrigin = 'http_client_url'
                    """,
                    rows=ep_call_rows,
                )

            # Link backend SQL string operations strictly to project-scoped Tables that actually exist
            for rel_type in ("READS", "WRITES"):
                subset = [row for row in sql_op_rows if row["operation"] == rel_type]
                if subset:
                    tx.run(
                        f"""
                        UNWIND $rows AS row
                        MATCH (src {{id: row.srcId}})
                        MATCH (t:Table)
                        WHERE toUpper(coalesce(t.projectName, t.systemName, '')) = $proj
                          AND toUpper(t.name) = row.tableName
                        MERGE (src)-[r:{rel_type}]->(t)
                        SET r.sourceFile = row.sourceFile,
                            r.startLine = row.startLine,
                            r.relationshipOrigin = 'ast_sql_literal'
                        """,
                        proj=proj,
                        rows=subset,
                    )
            tx.commit()

    invalidate_graph_cache()
    return {
        "project": proj,
        "modules": len(mod_rows),
        "classes": len(cls_rows),
        "functions": len(fn_rows),
        "endpoints": len(ep_rows),
        "variables": len(var_rows),
        "imports": len(imp_rows),
        "calls": len(call_rows) + len(ep_call_rows),
    }
