"""Idempotent Neo4j knowledge graph ingestion from normalized ProLeap AST data."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import Settings
from app.db.neo4j_client import Neo4jManager
from app.db.schema import ensure_schema
from app.ingestion.parser_service import COBOL_PROGRAM_EXTENSIONS, parse_cobol_program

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
) -> Dict[str, Any]:
    """Upsert a single parsed COBOL program and its evidence-backed edges into Neo4j."""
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
    source_file = str(parsed["file"])
    unsupported = parsed.get("unsupportedConstructs") or []
    validation_status = "partial_with_exec_blocks" if unsupported else "validated"

    # Build lookup maps from logical FD name -> canonical File node ID/name.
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

    with db.write_session() as session:
        # Remove previously ingested owned children/edges for this program so
        # re-ingesting an updated file never leaves stale or duplicate entities.
        session.run(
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
        # Also remove BusinessRule nodes tied strictly to this program.
        session.run(
            "MATCH (r:BusinessRule {programId: $program_id}) DETACH DELETE r",
            program_id=program_id,
        )

        # 1. Enterprise -> System -> Program
        session.run(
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
        )

        # 2. Sections
        for sec in parsed.get("sections") or []:
            sec_name = str(sec["name"]).upper()
            sec_id = f"sec:{program_id}:{sec_name}"
            session.run(
                """
                MATCH (p:Program {id: $prog_id})
                MERGE (sec:Section {id: $sec_id})
                SET sec.name = $sec_name,
                    sec.programId = $program_id,
                    sec.sourceFile = $source_file,
                    sec.startLine = $start_line,
                    sec.endLine = $end_line,
                    sec.snippet = $snippet,
                    sec.cobolKind = 'COBOL_SECTION',
                    sec.extractionMethod = $method,
                    sec.nodeType = 'Section'
                MERGE (p)-[r:DEFINES]->(sec)
                SET r.sourceFile = $source_file, r.startLine = $start_line,
                    r.endLine = $end_line, r.extractionMethod = $method
                """,
                prog_id=prog_node_id,
                sec_id=sec_id,
                sec_name=sec_name,
                program_id=program_id,
                source_file=source_file,
                start_line=sec.get("startLine"),
                end_line=sec.get("endLine"),
                snippet=sec.get("snippet"),
                method=EXTRACTION_METHOD,
            )

        # 3. Paragraphs (nested under Section if present, else under Program)
        for para in parsed.get("paragraphs") or []:
            para_name = str(para["name"]).upper()
            para_id = f"para:{program_id}:{para_name}"
            sec_name = para.get("section")
            parent_sec_id = f"sec:{program_id}:{sec_name.upper()}" if sec_name else None

            session.run(
                """
                MERGE (para:Paragraph {id: $para_id})
                SET para.name = $para_name,
                    para.programId = $program_id,
                    para.sectionName = $sec_name,
                    para.sourceFile = $source_file,
                    para.startLine = $start_line,
                    para.endLine = $end_line,
                    para.snippet = $snippet,
                    para.cobolKind = 'COBOL_PARAGRAPH',
                    para.extractionMethod = $method,
                    para.nodeType = 'Paragraph'
                """,
                para_id=para_id,
                para_name=para_name,
                program_id=program_id,
                sec_name=sec_name,
                source_file=source_file,
                start_line=para.get("startLine"),
                end_line=para.get("endLine"),
                snippet=para.get("snippet"),
                method=EXTRACTION_METHOD,
            )
            if parent_sec_id:
                session.run(
                    """
                    MATCH (sec:Section {id: $sec_id}), (para:Paragraph {id: $para_id})
                    MERGE (sec)-[r:DEFINES]->(para)
                    SET r.sourceFile = $source_file, r.startLine = $start_line,
                        r.endLine = $end_line, r.extractionMethod = $method
                    """,
                    sec_id=parent_sec_id,
                    para_id=para_id,
                    source_file=source_file,
                    start_line=para.get("startLine"),
                    end_line=para.get("endLine"),
                    method=EXTRACTION_METHOD,
                )
            else:
                session.run(
                    """
                    MATCH (p:Program {id: $prog_id}), (para:Paragraph {id: $para_id})
                    MERGE (p)-[r:DEFINES]->(para)
                    SET r.sourceFile = $source_file, r.startLine = $start_line,
                        r.endLine = $end_line, r.extractionMethod = $method
                    """,
                    prog_id=prog_node_id,
                    para_id=para_id,
                    source_file=source_file,
                    start_line=para.get("startLine"),
                    end_line=para.get("endLine"),
                    method=EXTRACTION_METHOD,
                )

        # 4. Variables & hierarchical CHILD_OF links
        var_id_by_name: Dict[str, str] = {}
        for var in parsed.get("variables") or []:
            v_name = str(var["name"]).upper()
            storage = str(var.get("storageSection") or "WORKING-STORAGE").upper()
            v_id = f"var:{program_id}:{storage}:{v_name}"
            var_id_by_name.setdefault(v_name, v_id)
            session.run(
                """
                MATCH (p:Program {id: $prog_id})
                MERGE (v:Variable {id: $v_id})
                SET v.name = $v_name,
                    v.programId = $program_id,
                    v.level = $level,
                    v.storageSection = $storage,
                    v.picture = $picture,
                    v.redefines = $redefines,
                    v.parentName = $parent_name,
                    v.sourceFile = $source_file,
                    v.startLine = $start_line,
                    v.endLine = $end_line,
                    v.extractionMethod = $method,
                    v.nodeType = 'Variable'
                MERGE (p)-[r:DEFINES]->(v)
                SET r.sourceFile = $source_file, r.startLine = $start_line,
                    r.endLine = $end_line, r.extractionMethod = $method
                """,
                prog_id=prog_node_id,
                v_id=v_id,
                v_name=v_name,
                program_id=program_id,
                level=var.get("level"),
                storage=storage,
                picture=var.get("picture"),
                redefines=var.get("redefines"),
                parent_name=var.get("parentName"),
                source_file=source_file,
                start_line=var.get("startLine"),
                end_line=var.get("endLine"),
                method=EXTRACTION_METHOD,
            )

        for var in parsed.get("variables") or []:
            parent_name = var.get("parentName")
            if parent_name and parent_name.upper() in var_id_by_name:
                v_name = str(var["name"]).upper()
                storage = str(var.get("storageSection") or "WORKING-STORAGE").upper()
                child_id = f"var:{program_id}:{storage}:{v_name}"
                parent_id = var_id_by_name[parent_name.upper()]
                if child_id != parent_id:
                    session.run(
                        """
                        MATCH (c:Variable {id: $cid}), (parent:Variable {id: $pid})
                        MERGE (c)-[:CHILD_OF]->(parent)
                        """,
                        cid=child_id,
                        pid=parent_id,
                    )

        # 5. Variable usages (Paragraph/Section -> USES -> Variable)
        for usage in parsed.get("variableUsages") or []:
            v_name = str(usage["variable"]).upper()
            v_id = var_id_by_name.get(v_name)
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
                session.run(
                    """
                    MATCH (owner {id: $owner_id}), (v:Variable {id: $v_id})
                    MERGE (owner)-[r:USES]->(v)
                    SET r.sourceFile = $source_file, r.startLine = $start_line,
                        r.endLine = $end_line, r.extractionMethod = $method
                    """,
                    owner_id=owner_id,
                    v_id=v_id,
                    source_file=source_file,
                    start_line=usage.get("startLine"),
                    end_line=usage.get("endLine"),
                    method=EXTRACTION_METHOD,
                )

        # 6. Files & READS / WRITES edges
        for fmeta in file_lookup.values():
            session.run(
                """
                MERGE (f:File {id: $fid})
                SET f.name = $fname,
                    f.assignedTo = coalesce($assigned_to, f.assignedTo),
                    f.entityKind = 'FILE_OR_TABLE',
                    f.nodeType = 'File'
                """,
                fid=fmeta["id"],
                fname=fmeta["name"],
                assigned_to=fmeta.get("assignedTo"),
            )

        for op in parsed.get("fileOps") or []:
            logical = str(op["file"]).upper()
            fmeta = file_lookup.get(logical) or {
                "id": _file_node_id(logical, None),
                "name": logical,
                "logicalName": logical,
            }
            rel_type = "READS" if op["operation"] == "READS" else "WRITES"
            para_name = op.get("paragraph")
            sec_name = op.get("section")
            evidence = f"{op['operation']} {logical} in {para_name or sec_name or program_id}"
            session.run(
                f"""
                MATCH (p:Program {{id: $prog_id}})
                MERGE (f:File {{id: $fid}})
                ON CREATE SET f.name = $fname, f.entityKind = 'FILE_OR_TABLE', f.nodeType = 'File'
                MERGE (p)-[r:{rel_type} {{logicalFile: $logical}}]->(f)
                SET r.sourceFile = $source_file,
                    r.startLine = $start_line,
                    r.endLine = $end_line,
                    r.viaParagraph = $para_name,
                    r.evidence = $evidence,
                    r.extractionMethod = $method
                """,
                prog_id=prog_node_id,
                fid=fmeta["id"],
                fname=fmeta["name"],
                logical=logical,
                source_file=source_file,
                start_line=op.get("startLine"),
                end_line=op.get("endLine"),
                para_name=para_name,
                evidence=evidence,
                method=EXTRACTION_METHOD,
            )
            if para_name:
                session.run(
                    f"""
                    MATCH (para:Paragraph {{id: $para_id}}), (f:File {{id: $fid}})
                    MERGE (para)-[r:{rel_type} {{logicalFile: $logical}}]->(f)
                    SET r.sourceFile = $source_file, r.startLine = $start_line,
                        r.endLine = $end_line, r.evidence = $evidence,
                        r.extractionMethod = $method
                    """,
                    para_id=f"para:{program_id}:{para_name.upper()}",
                    fid=fmeta["id"],
                    logical=logical,
                    source_file=source_file,
                    start_line=op.get("startLine"),
                    end_line=op.get("endLine"),
                    evidence=evidence,
                    method=EXTRACTION_METHOD,
                )

        # 7. PERFORM relationships (Paragraph -> Section | Paragraph)
        for perf in parsed.get("performs") or []:
            src_para = perf.get("paragraph")
            if not src_para:
                continue
            src_id = f"para:{program_id}:{src_para.upper()}"
            target_name = str(perf["target"]).upper()
            target_id = (
                f"sec:{program_id}:{target_name}"
                if perf.get("targetType") == "SECTION"
                else f"para:{program_id}:{target_name}"
            )
            session.run(
                """
                MATCH (src:Paragraph {id: $src_id}), (dst {id: $dst_id})
                MERGE (src)-[r:PERFORMS]->(dst)
                SET r.sourceFile = $source_file,
                    r.startLine = $start_line,
                    r.endLine = $end_line,
                    r.evidence = $evidence,
                    r.extractionMethod = $method
                """,
                src_id=src_id,
                dst_id=target_id,
                source_file=source_file,
                start_line=perf.get("startLine"),
                end_line=perf.get("endLine"),
                evidence=f"PERFORM {target_name}",
                method=EXTRACTION_METHOD,
            )

        # 8. CALL relationships (Program -> Program and Paragraph -> Program)
        for call in parsed.get("calls") or []:
            target_prog = str(call["targetProgram"]).upper()
            target_id = f"prog:{target_prog}"
            para_name = call.get("paragraph")
            sec_name = call.get("section")
            evidence = f"CALL '{target_prog}' from {para_name or sec_name or program_id}"
            session.run(
                """
                MATCH (src:Program {id: $src_id})
                MERGE (dst:Program {id: $dst_id})
                ON CREATE SET dst.name = $dst_name,
                              dst.programId = $dst_name,
                              dst.validationStatus = 'referenced_external',
                              dst.nodeType = 'Program'
                MERGE (src)-[r:CALLS {viaParagraph: coalesce($para_name, '')}]->(dst)
                SET r.sourceFile = $source_file,
                    r.startLine = $start_line,
                    r.endLine = $end_line,
                    r.viaSection = $sec_name,
                    r.evidence = $evidence,
                    r.extractionMethod = $method
                """,
                src_id=prog_node_id,
                dst_id=target_id,
                dst_name=target_prog,
                para_name=para_name,
                sec_name=sec_name,
                source_file=source_file,
                start_line=call.get("startLine"),
                end_line=call.get("endLine"),
                evidence=evidence,
                method=EXTRACTION_METHOD,
            )
            if para_name:
                session.run(
                    """
                    MATCH (para:Paragraph {id: $para_id}), (dst:Program {id: $dst_id})
                    MERGE (para)-[r:CALLS]->(dst)
                    SET r.sourceFile = $source_file, r.startLine = $start_line,
                        r.endLine = $end_line, r.evidence = $evidence,
                        r.extractionMethod = $method
                    """,
                    para_id=f"para:{program_id}:{para_name.upper()}",
                    dst_id=target_id,
                    source_file=source_file,
                    start_line=call.get("startLine"),
                    end_line=call.get("endLine"),
                    evidence=evidence,
                    method=EXTRACTION_METHOD,
                )

        # 9. Reliably extracted BusinessRules (IF / EVALUATE AST nodes)
        for rule in parsed.get("businessRules") or []:
            cond = str(rule["condition"])
            r_id = _rule_node_id(program_id, rule.get("startLine"), cond)
            r_name = f"{rule['kind']}: {cond}"
            para_name = rule.get("paragraph")
            sec_name = rule.get("section")
            session.run(
                """
                MATCH (p:Program {id: $prog_id})
                MERGE (br:BusinessRule {id: $rid})
                SET br.name = $rname,
                    br.kind = $kind,
                    br.condition = $condition,
                    br.programId = $program_id,
                    br.paragraphName = $para_name,
                    br.sectionName = $sec_name,
                    br.sourceFile = $source_file,
                    br.startLine = $start_line,
                    br.endLine = $end_line,
                    br.snippet = $snippet,
                    br.extractionMethod = $method,
                    br.nodeType = 'BusinessRule'
                MERGE (p)-[r:APPLIES]->(br)
                SET r.sourceFile = $source_file, r.startLine = $start_line,
                    r.endLine = $end_line, r.viaParagraph = $para_name,
                    r.extractionMethod = $method
                """,
                prog_id=prog_node_id,
                rid=r_id,
                rname=r_name,
                kind=rule["kind"],
                condition=cond,
                program_id=program_id,
                para_name=para_name,
                sec_name=sec_name,
                source_file=source_file,
                start_line=rule.get("startLine"),
                end_line=rule.get("endLine"),
                snippet=rule.get("snippet"),
                method=EXTRACTION_METHOD,
            )
            if para_name:
                session.run(
                    """
                    MATCH (para:Paragraph {id: $para_id}), (br:BusinessRule {id: $rid})
                    MERGE (para)-[r:APPLIES]->(br)
                    SET r.sourceFile = $source_file, r.startLine = $start_line,
                        r.endLine = $end_line, r.extractionMethod = $method
                    """,
                    para_id=f"para:{program_id}:{para_name.upper()}",
                    rid=r_id,
                    source_file=source_file,
                    start_line=rule.get("startLine"),
                    end_line=rule.get("endLine"),
                    method=EXTRACTION_METHOD,
                )

    return {
        "file": source_file,
        "programId": program_id,
        "system": system_name,
        "status": "ok",
        "validationStatus": validation_status,
        "counts": {
            "sections": len(parsed.get("sections") or []),
            "paragraphs": len(parsed.get("paragraphs") or []),
            "variables": len(parsed.get("variables") or []),
            "files": len(parsed.get("files") or []),
            "calls": len(parsed.get("calls") or []),
            "performs": len(parsed.get("performs") or []),
            "fileOps": len(parsed.get("fileOps") or []),
            "businessRules": len(parsed.get("businessRules") or []),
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
) -> Dict[str, Any]:
    """Parse and ingest all top-level COBOL program files (.cbl/.cob) in a directory."""
    if not directory.exists() or not directory.is_dir():
        raise FileNotFoundError(f"Sample directory not found: {directory}")

    ensure_schema(db)
    program_files = sorted(
        p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in COBOL_PROGRAM_EXTENSIONS
    )
    results: List[Dict[str, Any]] = []
    for src in program_files:
        parsed = parse_cobol_program(src, copybook_dir=directory, settings=settings)
        results.append(
            ingest_parsed_program(
                db,
                parsed,
                enterprise_name=enterprise_name,
                explicit_system=explicit_system,
            )
        )

    ok_count = sum(1 for r in results if r["status"] == "ok")
    err_count = len(results) - ok_count
    return {
        "directory": str(directory),
        "processed": len(results),
        "succeeded": ok_count,
        "failed": err_count,
        "results": results,
    }
