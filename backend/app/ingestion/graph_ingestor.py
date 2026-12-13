"""Idempotent Neo4j knowledge graph ingestion using batched UNWIND/MERGE transactions."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import Settings
from app.db.neo4j_client import Neo4jManager
from app.db.schema import ensure_schema
from app.ingestion.parser_service import COBOL_PROGRAM_EXTENSIONS, parse_cobol_program
from app.ingestion.sql_parser import extract_sql_table_ops

EXTRACTION_METHOD = "proleap-cobol-parser:2.4.0"

DEFAULT_SYSTEM_MAP = {
    "ACCTMGR": "LOAN-ORIGINATION",
    "RATECALC": "LOAN-ORIGINATION",
    "BATCHSET": "BATCH-SETTLEMENT",
    "RPTGEN": "REPORTING-AND-ANALYTICS",
    "AUDITLOG": "SHARED-INFRASTRUCTURE",
}


def infer_system_name(program_id: str, explicit_system: Optional[str]) -> str:
    if explicit_system and explicit_system.strip():
        return explicit_system.strip().upper()
    return DEFAULT_SYSTEM_MAP.get(program_id.upper(), "ENTERPRISE-COBOL")


def _file_node_id(logical_name: str, assigned_to: Optional[str]) -> str:
    """Use physical dataset name when available so shared files link across programs."""
    canonical = (assigned_to or logical_name).strip().upper()
    return f"file:{canonical}"


def _rule_node_id(program_id: str, start_line: Optional[int], condition: str) -> str:
    digest = hashlib.sha1(f"{program_id}:{start_line}:{condition}".encode("utf-8")).hexdigest()[:10]
    return f"rule:{program_id}:{start_line or 0}:{digest}"


def ingest_parsed_program(
    db: Neo4jManager,
    parsed: Dict[str, Any],
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
    explicit_system: Optional[str] = None,
    project_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Upsert a parsed COBOL program and its provenance-backed edges via batched UNWIND."""
    if parsed.get("status") != "ok":
        return {
            "file": parsed.get("file"),
            "status": "error",
            "error": parsed.get("error", "Unknown parser error"),
        }

    program_id = str(parsed["programId"]).upper()
    prog_node_id = f"prog:{program_id}"
    system_name = infer_system_name(program_id, explicit_system)
    system_id = f"sys:{system_name}"
    enterprise_id = "enterprise:default"
    source_file = str(parsed.get("relativePath") or parsed["file"])
    unsupported = parsed.get("unsupportedConstructs") or []
    validation_status = "partial_with_exec_blocks" if unsupported else "validated"

    file_lookup: Dict[str, Dict[str, Any]] = {}
    for f in parsed.get("files") or []:
        logical = str(f["logicalName"]).upper()
        assigned = f.get("assignedTo")
        fid = _file_node_id(logical, assigned)
        file_lookup[logical] = {
            "id": fid,
            "name": (assigned or logical).upper(),
            "logicalName": logical,
            "assignedTo": assigned,
            "startLine": f.get("startLine"),
            "endLine": f.get("endLine"),
        }

    sec_rows = [
        {
            "id": f"sec:{program_id}:{str(s['name']).upper()}",
            "name": str(s["name"]).upper(),
            "startLine": s.get("startLine"),
            "endLine": s.get("endLine"),
            "snippet": s.get("snippet"),
        }
        for s in (parsed.get("sections") or [])
    ]

    para_rows = []
    for p in parsed.get("paragraphs") or []:
        p_name = str(p["name"]).upper()
        sec_name = p.get("section")
        para_rows.append(
            {
                "id": f"para:{program_id}:{p_name}",
                "name": p_name,
                "sectionName": sec_name,
                "parentSecId": f"sec:{program_id}:{sec_name.upper()}" if sec_name else None,
                "startLine": p.get("startLine"),
                "endLine": p.get("endLine"),
                "snippet": p.get("snippet"),
            }
        )

    var_rows = []
    var_id_by_name: Dict[str, str] = {}
    for var in parsed.get("variables") or []:
        v_name = str(var["name"]).upper()
        storage = str(var.get("storageSection") or "WORKING-STORAGE").upper()
        v_id = f"var:{program_id}:{storage}:{v_name}"
        var_id_by_name.setdefault(v_name, v_id)
        var_rows.append(
            {
                "id": v_id,
                "name": v_name,
                "level": var.get("level"),
                "storage": storage,
                "picture": var.get("picture"),
                "redefines": var.get("redefines"),
                "parentName": var.get("parentName"),
                "startLine": var.get("startLine"),
                "endLine": var.get("endLine"),
            }
        )

    child_of_rows = []
    for vr in var_rows:
        p_name = vr.get("parentName")
        if p_name and p_name.upper() in var_id_by_name:
            pid = var_id_by_name[p_name.upper()]
            if vr["id"] != pid:
                child_of_rows.append({"cid": vr["id"], "pid": pid})

    usage_rows = []
    for usage in parsed.get("variableUsages") or []:
        v_id = var_id_by_name.get(str(usage["variable"]).upper())
        if not v_id:
            continue
        para_name = usage.get("paragraph")
        sec_name = usage.get("section")
        owner_id = (
            f"para:{program_id}:{para_name.upper()}"
            if para_name
            else (f"sec:{program_id}:{sec_name.upper()}" if sec_name else None)
        )
        if owner_id:
            usage_rows.append(
                {
                    "ownerId": owner_id,
                    "varId": v_id,
                    "startLine": usage.get("startLine"),
                    "endLine": usage.get("endLine"),
                }
            )

    file_node_rows = list(file_lookup.values())
    reads_rows = []
    writes_rows = []
    for op in parsed.get("fileOps") or []:
        logical = str(op["file"]).upper()
        fmeta = file_lookup.get(logical) or {
            "id": _file_node_id(logical, None),
            "name": logical,
            "logicalName": logical,
        }
        para_name = op.get("paragraph")
        sec_name = op.get("section")
        row = {
            "fid": fmeta["id"],
            "fname": fmeta["name"],
            "logical": logical,
            "paraName": para_name,
            "paraId": f"para:{program_id}:{para_name.upper()}" if para_name else None,
            "startLine": op.get("startLine"),
            "endLine": op.get("endLine"),
            "evidence": f"{op['operation']} {logical} in {para_name or sec_name or program_id}",
        }
        if op["operation"] == "READS":
            reads_rows.append(row)
        else:
            writes_rows.append(row)

    perform_rows = []
    for perf in parsed.get("performs") or []:
        src_para = perf.get("paragraph")
        if not src_para:
            continue
        target_name = str(perf["target"]).upper()
        perform_rows.append(
            {
                "srcId": f"para:{program_id}:{src_para.upper()}",
                "dstId": (
                    f"sec:{program_id}:{target_name}"
                    if perf.get("targetType") == "SECTION"
                    else f"para:{program_id}:{target_name}"
                ),
                "startLine": perf.get("startLine"),
                "endLine": perf.get("endLine"),
                "evidence": f"PERFORM {target_name}",
            }
        )

    call_rows = []
    for call in parsed.get("calls") or []:
        target_prog = str(call["targetProgram"]).upper()
        para_name = call.get("paragraph")
        sec_name = call.get("section")
        call_rows.append(
            {
                "dstId": f"prog:{target_prog}",
                "dstName": target_prog,
                "paraName": para_name,
                "paraId": f"para:{program_id}:{para_name.upper()}" if para_name else None,
                "secName": sec_name,
                "startLine": call.get("startLine"),
                "endLine": call.get("endLine"),
                "evidence": f"CALL '{target_prog}' from {para_name or sec_name or program_id}",
            }
        )

    rule_rows = []
    for rule in parsed.get("businessRules") or []:
        cond = str(rule["condition"])
        para_name = rule.get("paragraph")
        rule_rows.append(
            {
                "rid": _rule_node_id(program_id, rule.get("startLine"), cond),
                "rname": f"{rule['kind']}: {cond}",
                "kind": rule["kind"],
                "condition": cond,
                "paraName": para_name,
                "paraId": f"para:{program_id}:{para_name.upper()}" if para_name else None,
                "secName": rule.get("section"),
                "startLine": rule.get("startLine"),
                "endLine": rule.get("endLine"),
                "snippet": rule.get("snippet"),
            }
        )

    exec_sql_table_ops: List[Dict[str, Any]] = []
    for u in unsupported:
        raw_sql = u.get("rawText")
        if raw_sql and "SQL" in str(u.get("construct", "")).upper():
            for op in extract_sql_table_ops(str(raw_sql)):
                exec_sql_table_ops.append(
                    {
                        "tid": f"table:{op['table']}",
                        "tname": op["table"],
                        "operation": op["operation"],
                        "startLine": u.get("startLine"),
                        "evidence": f"EXEC SQL {op['operation']} {op['table']} in {source_file}",
                    }
                )

    copybook_refs = parsed.get("copybooks") or []

    meta = project_meta or {}
    with db.write_session() as session:
        with session.begin_transaction() as tx:
            tx.run(
                """
                MATCH (p:Program {id: $prog_id})
                OPTIONAL MATCH (p)-[r_out]->()
                DELETE r_out
                WITH p
                OPTIONAL MATCH (p)-[:DEFINES]->(child)
                WHERE child:Section OR child:Paragraph OR child:Variable
                DETACH DELETE child
                """,
                prog_id=prog_node_id,
            )
            tx.run("MATCH (r:BusinessRule {programId: $program_id}) DETACH DELETE r", program_id=program_id)

            tx.run(
                """
                MERGE (e:Enterprise {id: $ent_id})
                SET e.name = $ent_name, e.nodeType = 'Enterprise'
                MERGE (s:System {id: $sys_id})
                SET s.name = $sys_name, s.nodeType = 'System'
                MERGE (e)-[:HAS_SYSTEM]->(s)
                MERGE (p:Program {id: $prog_id})
                SET p.name = $program_id,
                    p.programId = $program_id,
                    p.systemId = $sys_id,
                    p.systemName = $sys_name,
                    p.sourceFile = $source_file,
                    p.author = $author,
                    p.lineCount = $line_count,
                    p.sha256 = $sha256,
                    p.extractionMethod = $extraction_method,
                    p.validationStatus = $validation_status,
                    p.unsupportedCount = $unsupported_count,
                    p.projectOrigin = $project_origin,
                    p.repoUrl = $repo_url,
                    p.repoBranch = $repo_branch,
                    p.repoCommit = $repo_commit,
                    p.nodeType = 'Program'
                MERGE (s)-[:CONTAINS_PROGRAM]->(p)
                """,
                ent_id=enterprise_id,
                ent_name=enterprise_name,
                sys_id=system_id,
                sys_name=system_name,
                prog_id=prog_node_id,
                program_id=program_id,
                source_file=source_file,
                author=parsed.get("author"),
                line_count=parsed.get("lineCount"),
                sha256=parsed.get("sha256"),
                extraction_method=EXTRACTION_METHOD,
                validation_status=validation_status,
                unsupported_count=len(unsupported),
                project_origin=meta.get("origin"),
                repo_url=meta.get("repoUrl"),
                repo_branch=meta.get("branch"),
                repo_commit=meta.get("commit"),
            )

            if sec_rows:
                tx.run(
                    """
                    MATCH (p:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (sec:Section {id: row.id})
                    SET sec.name = row.name,
                        sec.programId = $program_id,
                        sec.sourceFile = $source_file,
                        sec.startLine = row.startLine,
                        sec.endLine = row.endLine,
                        sec.snippet = row.snippet,
                        sec.cobolKind = 'COBOL_SECTION',
                        sec.extractionMethod = $method,
                        sec.nodeType = 'Section'
                    MERGE (p)-[r:DEFINES]->(sec)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=sec_rows,
                )

            if para_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MERGE (para:Paragraph {id: row.id})
                    SET para.name = row.name,
                        para.programId = $program_id,
                        para.sectionName = row.sectionName,
                        para.sourceFile = $source_file,
                        para.startLine = row.startLine,
                        para.endLine = row.endLine,
                        para.snippet = row.snippet,
                        para.cobolKind = 'COBOL_PARAGRAPH',
                        para.extractionMethod = $method,
                        para.nodeType = 'Paragraph'
                    """,
                    program_id=program_id,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=para_rows,
                )
                sec_paras = [r for r in para_rows if r["parentSecId"]]
                root_paras = [r for r in para_rows if not r["parentSecId"]]
                if sec_paras:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (sec:Section {id: row.parentSecId}), (para:Paragraph {id: row.id})
                        MERGE (sec)-[r:DEFINES]->(para)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.extractionMethod = $method
                        """,
                        source_file=source_file,
                        method=EXTRACTION_METHOD,
                        rows=sec_paras,
                    )
                if root_paras:
                    tx.run(
                        """
                        MATCH (p:Program {id: $prog_id})
                        UNWIND $rows AS row
                        MATCH (para:Paragraph {id: row.id})
                        MERGE (p)-[r:DEFINES]->(para)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.extractionMethod = $method
                        """,
                        prog_id=prog_node_id,
                        source_file=source_file,
                        method=EXTRACTION_METHOD,
                        rows=root_paras,
                    )

            if var_rows:
                tx.run(
                    """
                    MATCH (p:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (v:Variable {id: row.id})
                    SET v.name = row.name,
                        v.programId = $program_id,
                        v.level = row.level,
                        v.storageSection = row.storage,
                        v.picture = row.picture,
                        v.redefines = row.redefines,
                        v.parentName = row.parentName,
                        v.sourceFile = $source_file,
                        v.startLine = row.startLine,
                        v.endLine = row.endLine,
                        v.extractionMethod = $method,
                        v.nodeType = 'Variable'
                    MERGE (p)-[r:DEFINES]->(v)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=var_rows,
                )

            if child_of_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (c:Variable {id: row.cid}), (parent:Variable {id: row.pid})
                    MERGE (c)-[:CHILD_OF]->(parent)
                    """,
                    rows=child_of_rows,
                )

            if usage_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (owner {id: row.ownerId}), (v:Variable {id: row.varId})
                    MERGE (owner)-[r:USES]->(v)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.extractionMethod = $method
                    """,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=usage_rows,
                )

            if file_node_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MERGE (f:File {id: row.id})
                    SET f.name = row.name,
                        f.assignedTo = coalesce(row.assignedTo, f.assignedTo),
                        f.entityKind = 'FILE_OR_TABLE',
                        f.nodeType = 'File'
                    """,
                    rows=file_node_rows,
                )

            for rel_type, op_rows in (("READS", reads_rows), ("WRITES", writes_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        MATCH (p:Program {{id: $prog_id}})
                        UNWIND $rows AS row
                        MERGE (f:File {{id: row.fid}})
                        ON CREATE SET f.name = row.fname, f.entityKind = 'FILE_OR_TABLE', f.nodeType = 'File'
                        MERGE (p)-[r:{rel_type} {{logicalFile: row.logical}}]->(f)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.viaParagraph = row.paraName,
                            r.evidence = row.evidence, r.extractionMethod = $method
                        """,
                        prog_id=prog_node_id,
                        source_file=source_file,
                        method=EXTRACTION_METHOD,
                        rows=op_rows,
                    )
                    para_ops = [r for r in op_rows if r["paraId"]]
                    if para_ops:
                        tx.run(
                            f"""
                            UNWIND $rows AS row
                            MATCH (para:Paragraph {{id: row.paraId}}), (f:File {{id: row.fid}})
                            MERGE (para)-[r:{rel_type} {{logicalFile: row.logical}}]->(f)
                            SET r.sourceFile = $source_file, r.startLine = row.startLine,
                                r.endLine = row.endLine, r.evidence = row.evidence,
                                r.extractionMethod = $method
                            """,
                            source_file=source_file,
                            method=EXTRACTION_METHOD,
                            rows=para_ops,
                        )

            if perform_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (src:Paragraph {id: row.srcId}), (dst {id: row.dstId})
                    MERGE (src)-[r:PERFORMS]->(dst)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.evidence = row.evidence,
                        r.extractionMethod = $method
                    """,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=perform_rows,
                )

            if call_rows:
                tx.run(
                    """
                    MATCH (src:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (dst:Program {id: row.dstId})
                    ON CREATE SET dst.name = row.dstName,
                                  dst.programId = row.dstName,
                                  dst.validationStatus = 'referenced_external',
                                  dst.nodeType = 'Program'
                    MERGE (src)-[r:CALLS {viaParagraph: coalesce(row.paraName, '')}]->(dst)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.viaSection = row.secName,
                        r.evidence = row.evidence, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=call_rows,
                )
                para_calls = [r for r in call_rows if r["paraId"]]
                if para_calls:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (para:Paragraph {id: row.paraId}), (dst:Program {id: row.dstId})
                        MERGE (para)-[r:CALLS]->(dst)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.evidence = row.evidence,
                            r.extractionMethod = $method
                        """,
                        source_file=source_file,
                        method=EXTRACTION_METHOD,
                        rows=para_calls,
                    )

            if rule_rows:
                tx.run(
                    """
                    MATCH (p:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (br:BusinessRule {id: row.rid})
                    SET br.name = row.rname,
                        br.kind = row.kind,
                        br.condition = row.condition,
                        br.programId = $program_id,
                        br.paragraphName = row.paraName,
                        br.sectionName = row.secName,
                        br.sourceFile = $source_file,
                        br.startLine = row.startLine,
                        br.endLine = row.endLine,
                        br.snippet = row.snippet,
                        br.extractionMethod = $method,
                        br.nodeType = 'BusinessRule'
                    MERGE (p)-[r:APPLIES]->(br)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.viaParagraph = row.paraName,
                        r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=rule_rows,
                )
                para_rules = [r for r in rule_rows if r["paraId"]]
                if para_rules:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (para:Paragraph {id: row.paraId}), (br:BusinessRule {id: row.rid})
                        MERGE (para)-[r:APPLIES]->(br)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.extractionMethod = $method
                        """,
                        source_file=source_file,
                        method=EXTRACTION_METHOD,
                        rows=para_rules,
                    )

            for rel_type in ("READS", "WRITES"):
                sql_ops = [r for r in exec_sql_table_ops if r["operation"] == rel_type]
                if sql_ops:
                    tx.run(
                        f"""
                        MATCH (p:Program {{id: $prog_id}})
                        UNWIND $rows AS row
                        MERGE (t:Table {{id: row.tid}})
                        ON CREATE SET t.name = row.tname, t.nodeType = 'Table'
                        MERGE (p)-[r:{rel_type}]->(t)
                        SET r.sourceFile = $source_file,
                            r.startLine = row.startLine,
                            r.evidence = row.evidence,
                            r.relationshipOrigin = 'cobol_exec_sql',
                            r.extractionMethod = $method
                        """,
                        prog_id=prog_node_id,
                        source_file=source_file,
                        method=EXTRACTION_METHOD,
                        rows=sql_ops,
                    )

            if copybook_refs:
                tx.run(
                    """
                    MATCH (p:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (c:Copybook {id: row.id})
                    SET c.name = row.name, c.sourceFile = row.sourceFile, c.nodeType = 'Copybook'
                    MERGE (p)-[r:INCLUDES]->(c)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=copybook_refs,
                )

            tx.commit()

    from app.graph.queries import invalidate_graph_cache
    invalidate_graph_cache()

    return {
        "file": source_file,
        "programId": program_id,
        "system": system_name,
        "status": "ok",
        "validationStatus": validation_status,
        "counts": {
            "sections": len(sec_rows),
            "paragraphs": len(para_rows),
            "variables": len(var_rows),
            "files": len(file_node_rows),
            "calls": len(call_rows),
            "performs": len(perform_rows),
            "fileOps": len(reads_rows) + len(writes_rows),
            "businessRules": len(rule_rows),
            "unsupportedConstructs": len(unsupported),
        },
        "unsupportedConstructs": unsupported,
    }


def ingest_directory(
    db: Neo4jManager,
    directory: Path,
    settings: Settings,
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
    explicit_system: Optional[str] = None,
    project_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Recursively parse and ingest COBOL program files (.cbl/.cob) in a directory."""
    if not directory.exists() or not directory.is_dir():
        raise FileNotFoundError(f"Sample directory not found: {directory}")

    ensure_schema(db)
    ignore_dirs = {".git", "node_modules", "dist", "build", "target", "__pycache__", ".venv", "venv"}
    program_files = sorted(
        p
        for p in directory.rglob("*")
        if p.is_file()
        and p.suffix.lower() in COBOL_PROGRAM_EXTENSIONS
        and not any(part in ignore_dirs for part in p.relative_to(directory).parts)
        and "edge_cases" not in p.relative_to(directory).parts
    )
    copy_dirs = [directory] + sorted(
        {p.parent for p in directory.rglob("*.cpy") if not any(part in ignore_dirs for part in p.relative_to(directory).parts)}
    )
    results: List[Dict[str, Any]] = []
    for src in program_files:
        parsed = parse_cobol_program(src, copybook_dir=copy_dirs[0], settings=settings, extra_copybook_dirs=copy_dirs[1:])
        parsed["relativePath"] = str(src.relative_to(directory)).replace("\\", "/")
        results.append(
            ingest_parsed_program(
                db,
                parsed,
                enterprise_name=enterprise_name,
                explicit_system=explicit_system,
                project_meta=project_meta,
            )
        )

    ok_count = sum(1 for r in results if r["status"] == "ok")
    return {
        "directory": str(directory),
        "processed": len(results),
        "succeeded": ok_count,
        "failed": len(results) - ok_count,
        "results": results,
    }
