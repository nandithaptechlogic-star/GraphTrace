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


def resolve_project_namespace(
    project_name: Optional[str] = None,
    explicit_system: Optional[str] = None,
) -> str:
    """Resolve canonical uppercase project namespace for isolated COBOL ingestion."""
    if project_name and project_name.strip():
        return project_name.strip().upper()
    if explicit_system and explicit_system.strip():
        return explicit_system.strip().upper()
    return "DEFAULT"


def infer_system_name(
    program_id: str,
    explicit_system: Optional[str],
    project_name: Optional[str] = None,
) -> str:
    if explicit_system and explicit_system.strip():
        return explicit_system.strip().upper()
    proj = resolve_project_namespace(project_name, explicit_system)
    if proj == "DEFAULT":
        return DEFAULT_SYSTEM_MAP.get(program_id.upper(), "ENTERPRISE-COBOL")
    return proj


def _file_node_id(project_ns: str, logical_name: str, assigned_to: Optional[str]) -> str:
    """Use project-scoped physical dataset name so shared files link within the same project only."""
    canonical = (assigned_to or logical_name).strip().upper()
    return f"file:{project_ns}:{canonical}"


def _rule_node_id(project_ns: str, program_id: str, start_line: Optional[int], condition: str) -> str:
    digest = hashlib.sha1(f"{project_ns}:{program_id}:{start_line}:{condition}".encode("utf-8")).hexdigest()[:10]
    return f"rule:{project_ns}:{program_id}:{start_line or 0}:{digest}"


def ingest_parsed_program(
    db: Neo4jManager,
    parsed: Dict[str, Any],
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
    explicit_system: Optional[str] = None,
    project_meta: Optional[Dict[str, Any]] = None,
    project_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Upsert a parsed COBOL program and its project-scoped provenance-backed edges via batched UNWIND."""
    if parsed.get("status") != "ok":
        return {
            "file": parsed.get("file"),
            "status": "error",
            "error": parsed.get("error", "Unknown parser error"),
        }

    program_id = str(parsed["programId"]).upper()
    project_ns = resolve_project_namespace(project_name, explicit_system)
    prog_node_id = f"prog:{project_ns}:{program_id}"
    system_name = infer_system_name(program_id, explicit_system, project_name=project_ns)
    if project_ns == "DEFAULT":
        system_id = f"sys:{system_name}"
    elif system_name == project_ns:
        system_id = f"sys:{project_ns}"
    else:
        system_id = f"sys:{project_ns}:{system_name}"
    enterprise_id = "enterprise:default"
    source_file = str(parsed.get("relativePath") or parsed["file"])
    base_source_name = Path(str(parsed["file"])).name
    unsupported = parsed.get("unsupportedConstructs") or []
    validation_status = "partial_with_exec_blocks" if unsupported else "validated"

    def _orig_file(item: Dict[str, Any]) -> str:
        item_src = item.get("sourceFile")
        if item_src and str(item_src) != base_source_name:
            return str(item_src)
        return source_file

    file_lookup: Dict[str, Dict[str, Any]] = {}
    for f in parsed.get("files") or []:
        logical = str(f["logicalName"]).upper()
        assigned = f.get("assignedTo")
        fid = _file_node_id(project_ns, logical, assigned)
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
            "id": f"sec:{project_ns}:{program_id}:{str(s['name']).upper()}",
            "name": str(s["name"]).upper(),
            "sourceFile": _orig_file(s),
            "startLine": s.get("startLine"),
            "endLine": s.get("endLine"),
            "expandedStartLine": s.get("expandedStartLine"),
            "expandedEndLine": s.get("expandedEndLine"),
            "provenanceStatus": s.get("provenanceStatus") or ("exact" if s.get("startLine") else "unavailable"),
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
                "id": f"para:{project_ns}:{program_id}:{p_name}",
                "name": p_name,
                "sectionName": sec_name,
                "parentSecId": f"sec:{project_ns}:{program_id}:{sec_name.upper()}" if sec_name else None,
                "sourceFile": _orig_file(p),
                "startLine": p.get("startLine"),
                "endLine": p.get("endLine"),
                "expandedStartLine": p.get("expandedStartLine"),
                "expandedEndLine": p.get("expandedEndLine"),
                "provenanceStatus": p.get("provenanceStatus") or ("exact" if p.get("startLine") else "unavailable"),
                "snippet": p.get("snippet"),
            }
        )

    var_rows = []
    var_id_by_name: Dict[str, str] = {}
    for var in parsed.get("variables") or []:
        v_name = str(var["name"]).upper()
        storage = str(var.get("storageSection") or "WORKING-STORAGE").upper()
        v_id = f"var:{project_ns}:{program_id}:{storage}:{v_name}"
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
                "sourceFile": _orig_file(var),
                "startLine": var.get("startLine"),
                "endLine": var.get("endLine"),
                "expandedStartLine": var.get("expandedStartLine"),
                "expandedEndLine": var.get("expandedEndLine"),
                "provenanceStatus": var.get("provenanceStatus") or ("exact" if var.get("startLine") else "unavailable"),
                "snippet": var.get("snippet"),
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
            f"para:{project_ns}:{program_id}:{para_name.upper()}"
            if para_name
            else (f"sec:{project_ns}:{program_id}:{sec_name.upper()}" if sec_name else None)
        )
        if owner_id:
            usage_rows.append(
                {
                    "ownerId": owner_id,
                    "varId": v_id,
                    "sourceFile": _orig_file(usage),
                    "startLine": usage.get("startLine"),
                    "endLine": usage.get("endLine"),
                    "expandedStartLine": usage.get("expandedStartLine"),
                    "expandedEndLine": usage.get("expandedEndLine"),
                    "provenanceStatus": usage.get("provenanceStatus") or ("exact" if usage.get("startLine") else "unavailable"),
                }
            )

    file_node_rows = list(file_lookup.values())
    reads_rows = []
    writes_rows = []
    for op in parsed.get("fileOps") or []:
        logical = str(op["file"]).upper()
        fmeta = file_lookup.get(logical) or {
            "id": _file_node_id(project_ns, logical, None),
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
            "paraId": f"para:{project_ns}:{program_id}:{para_name.upper()}" if para_name else None,
            "sourceFile": _orig_file(op),
            "startLine": op.get("startLine"),
            "endLine": op.get("endLine"),
            "expandedStartLine": op.get("expandedStartLine"),
            "expandedEndLine": op.get("expandedEndLine"),
            "provenanceStatus": op.get("provenanceStatus") or ("exact" if op.get("startLine") else "unavailable"),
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
        perf_kind = perf.get("performKind") or "single"
        ev = (
            f"PERFORM {perf.get('rangeStart')} THRU {perf.get('rangeEnd')} -> {target_name}"
            if perf_kind == "thru_range" and perf.get("rangeStart") and perf.get("rangeEnd")
            else f"PERFORM {target_name}"
        )
        perform_rows.append(
            {
                "srcId": f"para:{project_ns}:{program_id}:{src_para.upper()}",
                "dstId": (
                    f"sec:{project_ns}:{program_id}:{target_name}"
                    if perf.get("targetType") == "SECTION"
                    else f"para:{project_ns}:{program_id}:{target_name}"
                ),
                "dstName": target_name,
                "performKind": perf_kind,
                "rangeStart": perf.get("rangeStart"),
                "rangeEnd": perf.get("rangeEnd"),
                "isRangeEndpoint": bool(perf.get("isRangeEndpoint", True)),
                "resolutionStatus": perf.get("resolutionStatus") or "resolved",
                "sourceFile": _orig_file(perf),
                "startLine": perf.get("startLine"),
                "endLine": perf.get("endLine"),
                "expandedStartLine": perf.get("expandedStartLine"),
                "expandedEndLine": perf.get("expandedEndLine"),
                "provenanceStatus": perf.get("provenanceStatus") or ("exact" if perf.get("startLine") else "unavailable"),
                "evidence": ev,
            }
        )

    static_call_rows = []
    dynamic_call_rows = []
    for call in parsed.get("calls") or []:
        para_name = call.get("paragraph")
        sec_name = call.get("section")
        if call.get("callKind") == "dynamic" or not call.get("targetProgram"):
            expr = str(call.get("targetExpression") or "UNKNOWN-EXPR").upper()
            dynamic_call_rows.append(
                {
                    "dynId": f"dyn:{project_ns}:{program_id}:{expr}",
                    "targetExpr": expr,
                    "varId": var_id_by_name.get(expr),
                    "paraName": para_name,
                    "paraId": f"para:{project_ns}:{program_id}:{para_name.upper()}" if para_name else None,
                    "secName": sec_name,
                    "sourceFile": _orig_file(call),
                    "startLine": call.get("startLine"),
                    "endLine": call.get("endLine"),
                    "expandedStartLine": call.get("expandedStartLine"),
                    "expandedEndLine": call.get("expandedEndLine"),
                    "provenanceStatus": call.get("provenanceStatus") or ("exact" if call.get("startLine") else "unavailable"),
                    "resolutionStatus": call.get("resolutionStatus") or "dynamic_unresolved",
                    "evidence": call.get("snippet") or f"CALL {expr} from {para_name or sec_name or program_id}",
                }
            )
        else:
            target_prog = str(call["targetProgram"]).upper()
            static_call_rows.append(
                {
                    "dstId": f"prog:{project_ns}:{target_prog}",
                    "dstName": target_prog,
                    "paraName": para_name,
                    "paraId": f"para:{project_ns}:{program_id}:{para_name.upper()}" if para_name else None,
                    "secName": sec_name,
                    "sourceFile": _orig_file(call),
                    "startLine": call.get("startLine"),
                    "endLine": call.get("endLine"),
                    "expandedStartLine": call.get("expandedStartLine"),
                    "expandedEndLine": call.get("expandedEndLine"),
                    "provenanceStatus": call.get("provenanceStatus") or ("exact" if call.get("startLine") else "unavailable"),
                    "resolutionStatus": call.get("resolutionStatus") or "static_literal",
                    "evidence": f"CALL '{target_prog}' from {para_name or sec_name or program_id}",
                }
            )

    rule_rows = []
    for rule in parsed.get("businessRules") or []:
        cond = str(rule["condition"])
        para_name = rule.get("paragraph")
        rule_rows.append(
            {
                "rid": _rule_node_id(project_ns, program_id, rule.get("startLine") or rule.get("expandedStartLine"), cond),
                "rname": f"{rule['kind']}: {cond}",
                "kind": rule["kind"],
                "condition": cond,
                "paraName": para_name,
                "paraId": f"para:{project_ns}:{program_id}:{para_name.upper()}" if para_name else None,
                "secName": rule.get("section"),
                "sourceFile": _orig_file(rule),
                "startLine": rule.get("startLine"),
                "endLine": rule.get("endLine"),
                "expandedStartLine": rule.get("expandedStartLine"),
                "expandedEndLine": rule.get("expandedEndLine"),
                "provenanceStatus": rule.get("provenanceStatus") or ("exact" if rule.get("startLine") else "unavailable"),
                "snippet": rule.get("snippet"),
            }
        )

    sql_id_prefix = f"{project_ns}:" if project_ns != "DEFAULT" else ""
    exec_sql_table_ops: List[Dict[str, Any]] = []
    for u in unsupported:
        raw_sql = u.get("rawText")
        if raw_sql and "SQL" in str(u.get("construct", "")).upper():
            for op in extract_sql_table_ops(str(raw_sql)):
                tname = op["table"]
                if op.get("explicitSchema"):
                    tschema = op["schemaName"]
                    tqname = op["qualifiedName"]
                    tid = f"table:{sql_id_prefix}{tqname}"
                    res_status = "schema_qualified"
                    t_res_status = None
                else:
                    if project_ns != "DEFAULT":
                        matches = db.run_read(
                            """
                            MATCH (t:Table)
                            WHERE toUpper(t.name) = $tname
                              AND toUpper(coalesce(t.projectName, '')) = $proj
                              AND coalesce(t.resolutionStatus, 'declared') <> 'ambiguous_multiple_schemas'
                            RETURN t.id AS id, t.schemaName AS schemaName, t.qualifiedName AS qname
                            """,
                            {"tname": tname, "proj": project_ns},
                        )
                    else:
                        matches = db.run_read(
                            """
                            MATCH (t:Table)
                            WHERE toUpper(t.name) = $tname
                              AND (
                                t.projectName IS NULL
                                OR toUpper(t.projectName) IN ['DEFAULT', toUpper(coalesce(t.schemaName, '')), 'BANKING_CORE']
                              )
                              AND coalesce(t.resolutionStatus, 'declared') <> 'ambiguous_multiple_schemas'
                            RETURN t.id AS id, t.schemaName AS schemaName, t.qualifiedName AS qname
                            """,
                            {"tname": tname},
                        )
                    if len(matches) == 1:
                        tid = matches[0]["id"]
                        tschema = matches[0].get("schemaName") or "DEFAULT"
                        tqname = matches[0].get("qname") or f"{tschema}.{tname}"
                        res_status = "resolved_unique_unqualified"
                        t_res_status = None
                    elif len(matches) > 1:
                        schemas_list = sorted({str(m.get("schemaName") or "DEFAULT") for m in matches})
                        tschema = "AMBIGUOUS"
                        tqname = f"AMBIGUOUS.{tname}"
                        tid = f"table:{sql_id_prefix}{tqname}"
                        res_status = "ambiguous_unqualified_sql"
                        t_res_status = "ambiguous_multiple_schemas"
                        u.setdefault(
                            "sqlAmbiguity",
                            f"Unqualified table '{tname}' matches multiple schemas {schemas_list}; not linked to either schema.",
                        )
                    else:
                        tschema = "DEFAULT"
                        tqname = f"DEFAULT.{tname}"
                        tid = f"table:{sql_id_prefix}{tqname}"
                        res_status = "unqualified_unresolved"
                        t_res_status = "unqualified_placeholder"

                exec_sql_table_ops.append(
                    {
                        "tid": tid,
                        "tname": tname,
                        "tschema": tschema,
                        "tqname": tqname,
                        "tResStatus": t_res_status,
                        "resStatus": res_status,
                        "operation": op["operation"],
                        "sourceFile": _orig_file(u),
                        "startLine": u.get("startLine"),
                        "expandedStartLine": u.get("expandedStartLine"),
                        "provenanceStatus": u.get("provenanceStatus") or ("exact" if u.get("startLine") else "unavailable"),
                        "evidence": f"EXEC SQL {op['operation']} {tqname if op.get('explicitSchema') else tname} in {source_file}",
                    }
                )

    copybook_refs = [
        {
            "id": f"copybook:{project_ns}:{str(cb['name']).upper()}",
            "name": str(cb["name"]).upper(),
            "sourceFile": cb.get("sourceFile") or f"{str(cb['name']).upper()}.cpy",
            "startLine": cb.get("startLine"),
            "snippet": cb.get("snippet"),
        }
        for cb in (parsed.get("copybooks") or [])
    ]

    meta = project_meta or {}
    with db.write_session() as session:
        with session.begin_transaction() as tx:
            tx.run(
                """
                MATCH (p:Program {id: $prog_id})
                OPTIONAL MATCH (p)-[r_out]->()
                DELETE r_out
                WITH p
                OPTIONAL MATCH (p)-[:DEFINES*1..2]->(child)
                WHERE child:Section OR child:Paragraph OR child:Variable
                DETACH DELETE child
                """,
                prog_id=prog_node_id,
            )
            tx.run(
                """
                MATCH (r:BusinessRule {programId: $program_id})
                WHERE toUpper(coalesce(r.projectName, 'DEFAULT')) = $proj
                DETACH DELETE r
                """,
                program_id=program_id,
                proj=project_ns,
            )
            tx.run(
                """
                MATCH (d:DynamicCallTarget {programId: $program_id})
                WHERE toUpper(coalesce(d.projectName, 'DEFAULT')) = $proj
                DETACH DELETE d
                """,
                program_id=program_id,
                proj=project_ns,
            )

            tx.run(
                """
                MERGE (e:Enterprise {id: $ent_id})
                SET e.name = $ent_name, e.nodeType = 'Enterprise'
                MERGE (s:System {id: $sys_id})
                SET s.name = $sys_name, s.projectName = $proj, s.nodeType = 'System'
                MERGE (e)-[:HAS_SYSTEM]->(s)
                MERGE (p:Program {id: $prog_id})
                    SET p.name = $program_id,
                    p.programId = $program_id,
                    p.systemId = $sys_id,
                    p.systemName = $sys_name,
                    p.projectName = $proj,
                    p.sourceFile = $source_file,
                    p.author = $author,
                    p.lineCount = $line_count,
                    p.expandedLineCount = $expanded_line_count,
                    p.snippet = $program_snippet,
                    p.provenanceStatus = 'exact',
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
                proj=project_ns,
                prog_id=prog_node_id,
                program_id=program_id,
                source_file=source_file,
                author=parsed.get("author"),
                line_count=parsed.get("lineCount"),
                expanded_line_count=parsed.get("expandedLineCount"),
                program_snippet=parsed.get("programSnippet"),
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
                        sec.systemName = $sys_name,
                        sec.projectName = $proj,
                        sec.sourceFile = row.sourceFile,
                        sec.startLine = row.startLine,
                        sec.endLine = row.endLine,
                        sec.expandedStartLine = row.expandedStartLine,
                        sec.expandedEndLine = row.expandedEndLine,
                        sec.provenanceStatus = row.provenanceStatus,
                        sec.snippet = row.snippet,
                        sec.cobolKind = 'COBOL_SECTION',
                        sec.extractionMethod = $method,
                        sec.nodeType = 'Section'
                    MERGE (p)-[r:DEFINES]->(sec)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.expandedEndLine = row.expandedEndLine, r.provenanceStatus = row.provenanceStatus,
                        r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    sys_name=system_name,
                    proj=project_ns,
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
                        para.systemName = $sys_name,
                        para.projectName = $proj,
                        para.sectionName = row.sectionName,
                        para.sourceFile = row.sourceFile,
                        para.startLine = row.startLine,
                        para.endLine = row.endLine,
                        para.expandedStartLine = row.expandedStartLine,
                        para.expandedEndLine = row.expandedEndLine,
                        para.provenanceStatus = row.provenanceStatus,
                        para.snippet = row.snippet,
                        para.cobolKind = 'COBOL_PARAGRAPH',
                        para.extractionMethod = $method,
                        para.nodeType = 'Paragraph'
                    """,
                    program_id=program_id,
                    sys_name=system_name,
                    proj=project_ns,
                    method=EXTRACTION_METHOD,
                    rows=para_rows,
                )
                sec_paras = [r for r in para_rows if r["parentSecId"]]
                root_paras = [r for r in para_rows if not r["parentSecId"]]
                if sec_paras:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (sec:Section {id: row.parentSecId})
                        MATCH (para:Paragraph {id: row.id})
                        MERGE (sec)-[r:DEFINES]->(para)
                        SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus, r.extractionMethod = $method
                        """,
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
                        SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus, r.extractionMethod = $method
                        """,
                        prog_id=prog_node_id,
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
                        v.systemName = $sys_name,
                        v.projectName = $proj,
                        v.level = row.level,
                        v.storageSection = row.storage,
                        v.picture = row.picture,
                        v.redefines = row.redefines,
                        v.parentName = row.parentName,
                        v.sourceFile = row.sourceFile,
                        v.startLine = row.startLine,
                        v.endLine = row.endLine,
                        v.expandedStartLine = row.expandedStartLine,
                        v.expandedEndLine = row.expandedEndLine,
                        v.provenanceStatus = row.provenanceStatus,
                        v.snippet = row.snippet,
                        v.extractionMethod = $method,
                        v.nodeType = 'Variable'
                    MERGE (p)-[r:DEFINES]->(v)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.provenanceStatus = row.provenanceStatus, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    sys_name=system_name,
                    proj=project_ns,
                    method=EXTRACTION_METHOD,
                    rows=var_rows,
                )

            if child_of_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (c:Variable {id: row.cid})
                    MATCH (parent:Variable {id: row.pid})
                    MERGE (c)-[:CHILD_OF]->(parent)
                    """,
                    rows=child_of_rows,
                )

            if usage_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (owner {id: row.ownerId})
                    MATCH (v:Variable {id: row.varId})
                    MERGE (owner)-[r:USES]->(v)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.provenanceStatus = row.provenanceStatus, r.extractionMethod = $method
                    """,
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
                        f.projectName = $proj,
                        f.systemName = coalesce(f.systemName, $sys_name),
                        f.entityKind = 'FILE_OR_TABLE',
                        f.nodeType = 'File'
                    """,
                    proj=project_ns,
                    sys_name=system_name,
                    rows=file_node_rows,
                )

            for rel_type, op_rows in (("READS", reads_rows), ("WRITES", writes_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        MATCH (p:Program {{id: $prog_id}})
                        UNWIND $rows AS row
                        MERGE (f:File {{id: row.fid}})
                        ON CREATE SET f.name = row.fname,
                                      f.projectName = $proj,
                                      f.systemName = $sys_name,
                                      f.entityKind = 'FILE_OR_TABLE',
                                      f.nodeType = 'File'
                        MERGE (p)-[r:{rel_type} {{logicalFile: row.logical}}]->(f)
                        SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus, r.viaParagraph = row.paraName,
                            r.evidence = row.evidence, r.extractionMethod = $method
                        """,
                        prog_id=prog_node_id,
                        proj=project_ns,
                        sys_name=system_name,
                        method=EXTRACTION_METHOD,
                        rows=op_rows,
                    )
                    para_ops = [r for r in op_rows if r["paraId"]]
                    if para_ops:
                        tx.run(
                            f"""
                            UNWIND $rows AS row
                            MATCH (para:Paragraph {{id: row.paraId}})
                            MATCH (f:File {{id: row.fid}})
                            MERGE (para)-[r:{rel_type} {{logicalFile: row.logical}}]->(f)
                            SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                                r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                                r.provenanceStatus = row.provenanceStatus, r.evidence = row.evidence,
                                r.extractionMethod = $method
                            """,
                            method=EXTRACTION_METHOD,
                            rows=para_ops,
                        )

            if perform_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (src:Paragraph {id: row.srcId})
                    MATCH (dst {id: row.dstId})
                    MERGE (src)-[r:PERFORMS {targetName: row.dstName, performLine: coalesce(row.startLine, row.expandedStartLine, -1)}]->(dst)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.provenanceStatus = row.provenanceStatus, r.performKind = row.performKind,
                        r.rangeStart = row.rangeStart, r.rangeEnd = row.rangeEnd,
                        r.isRangeEndpoint = row.isRangeEndpoint, r.resolutionStatus = row.resolutionStatus,
                        r.evidence = row.evidence, r.extractionMethod = $method
                    """,
                    method=EXTRACTION_METHOD,
                    rows=perform_rows,
                )

            if static_call_rows:
                tx.run(
                    """
                    MATCH (src:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (dst:Program {id: row.dstId})
                    ON CREATE SET dst.name = row.dstName,
                                  dst.programId = row.dstName,
                                  dst.projectName = $proj,
                                  dst.systemName = $sys_name,
                                  dst.validationStatus = 'referenced_external',
                                  dst.nodeType = 'Program'
                    MERGE (src)-[r:CALLS {viaParagraph: coalesce(row.paraName, '')}]->(dst)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.provenanceStatus = row.provenanceStatus, r.resolutionStatus = row.resolutionStatus,
                        r.viaSection = row.secName, r.evidence = row.evidence, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    proj=project_ns,
                    sys_name=system_name,
                    method=EXTRACTION_METHOD,
                    rows=static_call_rows,
                )
                para_calls = [r for r in static_call_rows if r["paraId"]]
                if para_calls:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (para:Paragraph {id: row.paraId})
                        MATCH (dst:Program {id: row.dstId})
                        MERGE (para)-[r:CALLS]->(dst)
                        SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus, r.resolutionStatus = row.resolutionStatus,
                            r.evidence = row.evidence, r.extractionMethod = $method
                        """,
                        method=EXTRACTION_METHOD,
                        rows=para_calls,
                    )

            if dynamic_call_rows:
                tx.run(
                    """
                    MATCH (src:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (d:DynamicCallTarget {id: row.dynId})
                    SET d.name = row.targetExpr,
                        d.targetExpression = row.targetExpr,
                        d.programId = $program_id,
                        d.systemName = $sys_name,
                        d.projectName = $proj,
                        d.sourceFile = row.sourceFile,
                        d.startLine = row.startLine,
                        d.endLine = row.endLine,
                        d.expandedStartLine = row.expandedStartLine,
                        d.provenanceStatus = row.provenanceStatus,
                        d.resolutionStatus = row.resolutionStatus,
                        d.extractionMethod = $method,
                        d.nodeType = 'DynamicCallTarget'
                    MERGE (src)-[r:DYNAMIC_CALLS {viaParagraph: coalesce(row.paraName, '')}]->(d)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.provenanceStatus = row.provenanceStatus, r.resolutionStatus = row.resolutionStatus,
                        r.targetExpression = row.targetExpr, r.evidence = row.evidence, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    sys_name=system_name,
                    proj=project_ns,
                    method=EXTRACTION_METHOD,
                    rows=dynamic_call_rows,
                )
                dyn_para = [r for r in dynamic_call_rows if r["paraId"]]
                if dyn_para:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (para:Paragraph {id: row.paraId})
                        MATCH (d:DynamicCallTarget {id: row.dynId})
                        MERGE (para)-[r:DYNAMIC_CALLS]->(d)
                        SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus, r.resolutionStatus = row.resolutionStatus,
                            r.targetExpression = row.targetExpr, r.evidence = row.evidence, r.extractionMethod = $method
                        """,
                        method=EXTRACTION_METHOD,
                        rows=dyn_para,
                    )
                dyn_vars = [r for r in dynamic_call_rows if r["varId"]]
                if dyn_vars:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (d:DynamicCallTarget {id: row.dynId})
                        MATCH (v:Variable {id: row.varId})
                        MERGE (d)-[r:USES]->(v)
                        SET r.resolutionStatus = 'dynamic_dispatch_variable', r.extractionMethod = $method
                        """,
                        method=EXTRACTION_METHOD,
                        rows=dyn_vars,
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
                        br.systemName = $sys_name,
                        br.projectName = $proj,
                        br.paragraphName = row.paraName,
                        br.sectionName = row.secName,
                        br.sourceFile = row.sourceFile,
                        br.startLine = row.startLine,
                        br.endLine = row.endLine,
                        br.expandedStartLine = row.expandedStartLine,
                        br.expandedEndLine = row.expandedEndLine,
                        br.provenanceStatus = row.provenanceStatus,
                        br.snippet = row.snippet,
                        br.extractionMethod = $method,
                        br.nodeType = 'BusinessRule'
                    MERGE (p)-[r:APPLIES]->(br)
                    SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                        r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                        r.provenanceStatus = row.provenanceStatus, r.viaParagraph = row.paraName,
                        r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    program_id=program_id,
                    sys_name=system_name,
                    proj=project_ns,
                    method=EXTRACTION_METHOD,
                    rows=rule_rows,
                )
                para_rules = [r for r in rule_rows if r["paraId"]]
                if para_rules:
                    tx.run(
                        """
                        UNWIND $rows AS row
                        MATCH (para:Paragraph {id: row.paraId})
                        MATCH (br:BusinessRule {id: row.rid})
                        MERGE (para)-[r:APPLIES]->(br)
                        SET r.sourceFile = row.sourceFile, r.startLine = row.startLine,
                            r.endLine = row.endLine, r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus, r.extractionMethod = $method
                        """,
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
                        ON CREATE SET t.name = row.tname, t.schemaName = row.tschema,
                                      t.qualifiedName = row.tqname, t.nodeType = 'Table',
                                      t.projectName = $proj,
                                      t.systemName = coalesce($sys_name, row.tschema),
                                      t.resolutionStatus = row.tResStatus
                        MERGE (p)-[r:{rel_type}]->(t)
                        SET r.sourceFile = row.sourceFile,
                            r.startLine = row.startLine,
                            r.expandedStartLine = row.expandedStartLine,
                            r.provenanceStatus = row.provenanceStatus,
                            r.resolutionStatus = row.resStatus,
                            r.evidence = row.evidence,
                            r.relationshipOrigin = 'cobol_exec_sql',
                            r.extractionMethod = $method
                        """,
                        prog_id=prog_node_id,
                        proj=project_ns,
                        sys_name=system_name,
                        method=EXTRACTION_METHOD,
                        rows=sql_ops,
                    )

            if copybook_refs:
                tx.run(
                    """
                    MATCH (p:Program {id: $prog_id})
                    UNWIND $rows AS row
                    MERGE (c:Copybook {id: row.id})
                    SET c.name = row.name,
                        c.projectName = $proj,
                        c.systemName = coalesce(c.systemName, $sys_name),
                        c.sourceFile = row.sourceFile,
                        c.snippet = coalesce(row.snippet, c.snippet),
                        c.nodeType = 'Copybook'
                    MERGE (p)-[r:INCLUDES]->(c)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    proj=project_ns,
                    sys_name=system_name,
                    source_file=source_file,
                    method=EXTRACTION_METHOD,
                    rows=copybook_refs,
                )

            tx.run(
                """
                MATCH (c:Copybook {projectName: $proj})
                WHERE NOT ()-[:INCLUDES]->(c)
                DETACH DELETE c
                """,
                proj=project_ns,
            )

            tx.commit()

    from app.graph.queries import invalidate_graph_cache
    invalidate_graph_cache()

    return {
        "file": source_file,
        "programId": program_id,
        "programNodeId": prog_node_id,
        "projectName": project_ns,
        "system": system_name,
        "status": "ok",
        "validationStatus": validation_status,
        "counts": {
            "sections": len(sec_rows),
            "paragraphs": len(para_rows),
            "variables": len(var_rows),
            "files": len(file_node_rows),
            "calls": len(static_call_rows),
            "dynamicCalls": len(dynamic_call_rows),
            "performs": len(perform_rows),
            "fileOps": len(reads_rows) + len(writes_rows),
            "businessRules": len(rule_rows),
            "unsupportedConstructs": len(unsupported),
        },
        "unsupportedConstructs": unsupported,
    }


def delete_project_graph(db: Neo4jManager, project_name: str) -> Dict[str, Any]:
    """Delete all graph entities and relationships belonging strictly to `project_name`."""
    proj = (project_name or "").strip().upper()
    if not proj:
        raise ValueError("Project name must not be empty.")
    with db.write_session() as session:
        with session.begin_transaction() as tx:
            res = tx.run(
                """
                MATCH (n)
                WHERE NOT n:Enterprise
                  AND (
                    toUpper(coalesce(n.projectName, '')) = $proj
                    OR ($proj = 'DEFAULT' AND n.projectName IS NULL AND toUpper(coalesce(n.systemName, '')) IN ['LOAN-ORIGINATION', 'BATCH-SETTLEMENT', 'REPORTING-AND-ANALYTICS', 'SHARED-INFRASTRUCTURE', 'ENTERPRISE-COBOL'])
                  )
                WITH collect(n) AS targets, count(n) AS deletedCount
                FOREACH (t IN targets | DETACH DELETE t)
                RETURN deletedCount
                """,
                proj=proj,
            ).single()
            deleted_nodes = int(res["deletedCount"]) if res else 0

            orphan_sys = tx.run(
                """
                MATCH (s:System)
                WHERE toUpper(coalesce(s.projectName, '')) = $proj
                   OR (s.id = $sys_id AND NOT (s)-[:CONTAINS|CONTAINS_PROGRAM]->())
                WITH collect(s) AS targets, count(s) AS cnt
                FOREACH (t IN targets | DETACH DELETE t)
                RETURN cnt
                """,
                proj=proj,
                sys_id=f"sys:{proj}",
            ).single()
            deleted_systems = int(orphan_sys["cnt"]) if orphan_sys else 0

            tx.run(
                """
                MATCH (e:Enterprise)
                WHERE NOT (e)-[:HAS_SYSTEM]->()
                DETACH DELETE e
                """
            )
            tx.commit()

    from app.graph.queries import invalidate_graph_cache
    invalidate_graph_cache()
    return {"project": proj, "deletedNodes": deleted_nodes + deleted_systems, "status": "deleted"}


def migrate_legacy_cobol_nodes(db: Neo4jManager, target_project: str = "DEFAULT") -> Dict[str, Any]:
    """Migrate pre-Phase-1 unscoped COBOL nodes (`prog:X`, `file:X`, etc.) to `:<PROJ>:` IDs without duplicates."""
    proj = resolve_project_namespace(target_project)
    specs = [
        ("Program", "prog:", 2),
        ("Copybook", "copybook:", 2),
        ("File", "file:", 2),
        ("Section", "sec:", 3),
        ("Paragraph", "para:", 3),
        ("DynamicCallTarget", "dyn:", 3),
        ("Variable", "var:", 4),
        ("BusinessRule", "rule:", 4),
    ]
    migrated = 0
    deduped = 0
    with db.write_session() as session:
        with session.begin_transaction() as tx:
            for label, prefix, legacy_parts in specs:
                rows = tx.run(
                    f"""
                    MATCH (n:{label})
                    WHERE n.id STARTS WITH $prefix
                      AND size(split(n.id, ':')) = $parts
                      AND n.projectName IS NULL
                    RETURN n.id AS oldId
                    """,
                    prefix=prefix,
                    parts=legacy_parts,
                ).data()
                for row in rows:
                    old_id = row["oldId"]
                    suffix = old_id[len(prefix) :]
                    new_id = f"{prefix}{proj}:{suffix}"
                    exists = tx.run(
                        f"MATCH (m:{label} {{id: $new_id}}) RETURN count(m) AS cnt",
                        new_id=new_id,
                    ).single()
                    if exists and int(exists["cnt"]) > 0:
                        tx.run(f"MATCH (n:{label} {{id: $old_id}}) DETACH DELETE n", old_id=old_id)
                        deduped += 1
                    else:
                        tx.run(
                            f"""
                            MATCH (n:{label} {{id: $old_id}})
                            SET n.id = $new_id,
                                n.projectName = $proj,
                                n.systemName = coalesce(n.systemName, $proj)
                            """,
                            old_id=old_id,
                            new_id=new_id,
                            proj=proj,
                        )
                        migrated += 1

            # Also tag legacy BANKING sample System nodes with projectName if still unset
            tx.run(
                """
                MATCH (s:System)
                WHERE s.projectName IS NULL
                  AND (s)-[:CONTAINS_PROGRAM]->(:Program {projectName: $proj})
                SET s.projectName = $proj
                """,
                proj=proj,
            )
            tx.commit()

    from app.graph.queries import invalidate_graph_cache
    invalidate_graph_cache()
    return {"project": proj, "migrated": migrated, "deduplicated": deduped}


def ingest_directory(
    db: Neo4jManager,
    directory: Path,
    settings: Settings,
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
    explicit_system: Optional[str] = None,
    project_meta: Optional[Dict[str, Any]] = None,
    project_name: Optional[str] = None,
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
                project_name=project_name,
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
