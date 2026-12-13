"""Idempotent Neo4j ingestion for schema-qualified SQL DDL tables, columns, keys, views, and procedures."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.db.neo4j_client import Neo4jManager
from app.graph.queries import invalidate_graph_cache


def ingest_parsed_sql(
    db: Neo4jManager,
    parsed_sql: Dict[str, Any],
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
    explicit_system: Optional[str] = None,
    project_meta: Optional[Dict[str, Any]] = None,
    project_name: Optional[str] = None,
) -> Dict[str, Any]:
    if parsed_sql.get("status") != "ok":
        return {
            "file": parsed_sql.get("file"),
            "status": "error" if parsed_sql.get("diagnostics") else "skipped",
            "language": "SQL_DDL",
            "diagnostics": parsed_sql.get("diagnostics") or ["No DDL objects found."],
        }

    source_file = str(parsed_sql["file"])
    tables = parsed_sql.get("tables") or []
    fks = parsed_sql.get("foreignKeys") or []
    indexes = parsed_sql.get("indexes") or []
    views = parsed_sql.get("views") or []
    procs = parsed_sql.get("procedures") or []
    triggers = parsed_sql.get("triggers") or []
    meta = project_meta or {}
    proj = project_name.strip().upper() if project_name and project_name.strip() else None
    id_prefix = f"{proj}:" if proj else ""

    index_by_table: Dict[str, List[str]] = {}
    for idx in indexes:
        qkey = (idx.get("qualifiedTable") or f"{idx.get('schemaName', 'DEFAULT')}.{idx['table']}").upper()
        index_by_table.setdefault(qkey, []).append(f"{idx['name']}({','.join(idx['columns'])})")

    table_rows = []
    col_rows = []
    for tbl in tables:
        sql_schema = str(tbl.get("schemaName") or "DEFAULT").upper()
        t_name = str(tbl["name"]).upper()
        qname = str(tbl.get("qualifiedName") or f"{sql_schema}.{t_name}").upper()
        t_id = f"table:{id_prefix}{qname}"
        sys_name = (proj or explicit_system or sql_schema or "DATABASE-SCHEMA").upper()
        sys_id = f"sys:{sys_name}"

        table_rows.append(
            {
                "id": t_id,
                "name": t_name,
                "schemaName": sql_schema,
                "qualifiedName": qname,
                "sysId": sys_id,
                "sysName": sys_name,
                "primaryKeys": tbl.get("primaryKeys") or [],
                "indexes": index_by_table.get(qname, []),
                "constraints": tbl.get("constraints") or [],
                "startLine": tbl.get("startLine"),
                "endLine": tbl.get("endLine"),
                "snippet": tbl.get("snippet"),
            }
        )
        for col in tbl.get("columns") or []:
            col_rows.append(
                {
                    "id": f"col:{id_prefix}{qname}:{col['name']}",
                    "name": col["name"],
                    "tableId": t_id,
                    "tableName": t_name,
                    "schemaName": sql_schema,
                    "qualifiedTable": qname,
                    "dataType": col["dataType"],
                    "nullable": col["nullable"],
                    "isPrimaryKey": col["isPrimaryKey"],
                    "startLine": col.get("startLine"),
                    "endLine": col.get("endLine"),
                    "snippet": col.get("snippet"),
                }
            )

    fk_rows = []
    for fk in fks:
        src_q = str(fk.get("sourceQualifiedName") or f"{fk.get('sourceSchema', 'DEFAULT')}.{fk['sourceTable']}").upper()
        tgt_schema = str(fk.get("targetSchema") or fk.get("sourceSchema") or "DEFAULT").upper()
        tgt_name = str(fk["targetTable"]).upper()
        tgt_q = str(fk.get("targetQualifiedName") or f"{tgt_schema}.{tgt_name}").upper()
        fk_rows.append(
            {
                "srcId": f"table:{id_prefix}{src_q}",
                "tgtId": f"table:{id_prefix}{tgt_q}",
                "tgtName": tgt_name,
                "tgtSchema": tgt_schema,
                "tgtQ": tgt_q,
                "constraintName": fk.get("constraintName") or "FK",
                "columns": ",".join(fk.get("columns") or []),
                "targetColumns": ",".join(fk.get("targetColumns") or []),
                "startLine": fk.get("startLine"),
            }
        )

    view_rows = []
    view_dep_rows = []
    for v in views:
        v_schema = str(v.get("schemaName") or "DEFAULT").upper()
        v_name = str(v["name"]).upper()
        v_q = str(v.get("qualifiedName") or f"{v_schema}.{v_name}").upper()
        vid = f"view:{id_prefix}{v_q}"
        sys_name = (proj or explicit_system or v_schema or "DATABASE-SCHEMA").upper()
        view_rows.append(
            {
                "id": vid,
                "name": v_name,
                "schemaName": v_schema,
                "qualifiedName": v_q,
                "sysId": f"sys:{sys_name}",
                "sysName": sys_name,
                "startLine": v.get("startLine"),
                "endLine": v.get("endLine"),
                "snippet": v.get("snippet"),
            }
        )
        for dep in v.get("dependencies") or []:
            dep_q = str(dep.get("qualifiedName") or f"{v_schema}.{dep['table']}").upper()
            view_dep_rows.append(
                {
                    "vid": vid,
                    "tid": f"table:{id_prefix}{dep_q}",
                    "tname": str(dep["table"]).upper(),
                    "tschema": str(dep.get("schemaName") or v_schema).upper(),
                    "tqname": dep_q,
                    "startLine": v.get("startLine"),
                }
            )

    proc_rows = []
    proc_read_rows = []
    proc_write_rows = []
    for p in procs:
        sp_schema = str(p.get("schemaName") or "DEFAULT").upper()
        sp_name = str(p["name"]).upper()
        sp_q = str(p.get("qualifiedName") or f"{sp_schema}.{sp_name}").upper()
        pid = f"sproc:{id_prefix}{sp_q}"
        sys_name = (proj or explicit_system or sp_schema or "DATABASE-SCHEMA").upper()
        proc_rows.append(
            {
                "id": pid,
                "name": sp_name,
                "schemaName": sp_schema,
                "qualifiedName": sp_q,
                "sysId": f"sys:{sys_name}",
                "sysName": sys_name,
                "startLine": p.get("startLine"),
                "endLine": p.get("endLine"),
                "snippet": p.get("snippet"),
            }
        )
        for op in p.get("tableOps") or []:
            dep_q = str(op.get("qualifiedName") or f"{sp_schema}.{op['table']}").upper()
            row = {
                "pid": pid,
                "tid": f"table:{id_prefix}{dep_q}",
                "tname": str(op["table"]).upper(),
                "tschema": str(op.get("schemaName") or sp_schema).upper(),
                "tqname": dep_q,
                "startLine": p.get("startLine"),
            }
            if op["operation"] == "READS":
                proc_read_rows.append(row)
            else:
                proc_write_rows.append(row)

    trigger_rows = []
    trigger_read_rows = []
    trigger_write_rows = []
    for tr in triggers:
        tr_schema = str(tr.get("schemaName") or tr.get("tableSchema") or "DEFAULT").upper()
        tr_name = str(tr["name"]).upper()
        tr_q = str(tr.get("qualifiedName") or f"{tr_schema}.{tr_name}").upper()
        tbl_q = str(tr.get("qualifiedTable") or f"{tr_schema}.{tr['table']}").upper()
        tr_id = f"trig:{id_prefix}{tr_q}"
        tbl_id = f"table:{id_prefix}{tbl_q}"
        sys_name = (proj or explicit_system or tr_schema or "DATABASE-SCHEMA").upper()
        trigger_rows.append(
            {
                "id": tr_id,
                "name": tr_name,
                "schemaName": tr_schema,
                "qualifiedName": tr_q,
                "tableId": tbl_id,
                "tableName": str(tr["table"]).upper(),
                "qualifiedTable": tbl_q,
                "timing": tr.get("timing"),
                "events": tr.get("events") or [],
                "sysId": f"sys:{sys_name}",
                "sysName": sys_name,
                "startLine": tr.get("startLine"),
                "endLine": tr.get("endLine"),
                "snippet": tr.get("snippet"),
            }
        )
        for op in tr.get("tableOps") or []:
            dep_q = str(op.get("qualifiedName") or f"{tr_schema}.{op['table']}").upper()
            row = {
                "trId": tr_id,
                "tid": f"table:{id_prefix}{dep_q}",
                "tname": str(op["table"]).upper(),
                "tschema": str(op.get("schemaName") or tr_schema).upper(),
                "tqname": dep_q,
                "startLine": tr.get("startLine"),
            }
            if op["operation"] == "READS":
                trigger_read_rows.append(row)
            else:
                trigger_write_rows.append(row)

    with db.write_session() as session:
        with session.begin_transaction() as tx:
            if table_rows:
                tx.run(
                    """
                    MERGE (e:Enterprise {id: 'enterprise:default'})
                    SET e.name = $ent_name, e.nodeType = 'Enterprise'
                    WITH e
                    UNWIND $rows AS row
                    MERGE (s:System {id: row.sysId})
                    SET s.name = row.sysName, s.projectName = coalesce($proj, row.sysName), s.nodeType = 'System'
                    MERGE (e)-[:HAS_SYSTEM]->(s)
                    MERGE (t:Table {id: row.id})
                    SET t.name = row.name,
                        t.schemaName = row.schemaName,
                        t.qualifiedName = row.qualifiedName,
                        t.systemName = row.sysName,
                        t.projectName = coalesce($proj, row.sysName),
                        t.primaryKeys = row.primaryKeys,
                        t.indexes = row.indexes,
                        t.constraints = row.constraints,
                        t.sourceFile = $source_file,
                        t.startLine = row.startLine,
                        t.endLine = row.endLine,
                        t.snippet = row.snippet,
                        t.extractionMethod = 'cognivex-sql-ddl:1.1',
                        t.relationshipOrigin = 'declared_ddl',
                        t.projectOrigin = $origin,
                        t.nodeType = 'Table'
                    MERGE (s)-[:CONTAINS]->(t)
                    """,
                    ent_name=enterprise_name,
                    source_file=source_file,
                    origin=meta.get("origin"),
                    proj=proj,
                    rows=table_rows,
                )

            if col_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (t:Table {id: row.tableId})
                    MERGE (c:Column {id: row.id})
                    SET c.name = row.name,
                        c.tableName = row.tableName,
                        c.schemaName = row.schemaName,
                        c.qualifiedTable = row.qualifiedTable,
                        c.projectName = coalesce($proj, c.projectName),
                        c.dataType = row.dataType,
                        c.nullable = row.nullable,
                        c.isPrimaryKey = row.isPrimaryKey,
                        c.sourceFile = $source_file,
                        c.startLine = row.startLine,
                        c.endLine = row.endLine,
                        c.snippet = row.snippet,
                        c.extractionMethod = 'cognivex-sql-ddl:1.1',
                        c.nodeType = 'Column'
                    MERGE (t)-[:HAS_COLUMN {relationshipOrigin: 'declared_ddl'}]->(c)
                    """,
                    source_file=source_file,
                    proj=proj,
                    rows=col_rows,
                )

            if fk_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (src:Table {id: row.srcId})
                    MERGE (tgt:Table {id: row.tgtId})
                    ON CREATE SET tgt.name = row.tgtName, tgt.schemaName = row.tgtSchema,
                                  tgt.qualifiedName = row.tgtQ, tgt.nodeType = 'Table'
                    MERGE (src)-[r:REFERENCES {constraintName: row.constraintName, columns: row.columns}]->(tgt)
                    SET r.targetColumns = row.targetColumns,
                        r.sourceFile = $source_file,
                        r.startLine = row.startLine,
                        r.relationshipOrigin = 'declared_ddl'
                    """,
                    source_file=source_file,
                    rows=fk_rows,
                )

            if view_rows:
                tx.run(
                    """
                    MERGE (e:Enterprise {id: 'enterprise:default'})
                    WITH e
                    UNWIND $rows AS row
                    MERGE (s:System {id: row.sysId})
                    SET s.name = row.sysName, s.projectName = coalesce($proj, row.sysName), s.nodeType = 'System'
                    MERGE (e)-[:HAS_SYSTEM]->(s)
                    MERGE (v:View {id: row.id})
                    SET v.name = row.name,
                        v.schemaName = row.schemaName,
                        v.qualifiedName = row.qualifiedName,
                        v.systemName = row.sysName,
                        v.projectName = coalesce($proj, row.sysName),
                        v.sourceFile = $source_file,
                        v.startLine = row.startLine,
                        v.endLine = row.endLine,
                        v.snippet = row.snippet,
                        v.extractionMethod = 'cognivex-sql-ddl:1.1',
                        v.nodeType = 'View'
                    MERGE (s)-[:CONTAINS]->(v)
                    """,
                    source_file=source_file,
                    proj=proj,
                    rows=view_rows,
                )
            if view_dep_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (v:View {id: row.vid})
                    MERGE (t:Table {id: row.tid})
                    ON CREATE SET t.name = row.tname, t.schemaName = row.tschema,
                                  t.qualifiedName = row.tqname, t.nodeType = 'Table'
                    MERGE (v)-[r:READS]->(t)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine, r.relationshipOrigin = 'declared_ddl'
                    """,
                    source_file=source_file,
                    rows=view_dep_rows,
                )

            if proc_rows:
                tx.run(
                    """
                    MERGE (e:Enterprise {id: 'enterprise:default'})
                    WITH e
                    UNWIND $rows AS row
                    MERGE (s:System {id: row.sysId})
                    SET s.name = row.sysName, s.projectName = coalesce($proj, row.sysName), s.nodeType = 'System'
                    MERGE (e)-[:HAS_SYSTEM]->(s)
                    MERGE (sp:StoredProcedure {id: row.id})
                    SET sp.name = row.name,
                        sp.schemaName = row.schemaName,
                        sp.qualifiedName = row.qualifiedName,
                        sp.systemName = row.sysName,
                        sp.projectName = coalesce($proj, row.sysName),
                        sp.sourceFile = $source_file,
                        sp.startLine = row.startLine,
                        sp.endLine = row.endLine,
                        sp.snippet = row.snippet,
                        sp.extractionMethod = 'cognivex-sql-ddl:1.1',
                        sp.nodeType = 'StoredProcedure'
                    MERGE (s)-[:CONTAINS]->(sp)
                    """,
                    source_file=source_file,
                    proj=proj,
                    rows=proc_rows,
                )
            for rel_type, op_rows in (("READS", proc_read_rows), ("WRITES", proc_write_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        UNWIND $rows AS row
                        MATCH (sp:StoredProcedure {{id: row.pid}})
                        MERGE (t:Table {{id: row.tid}})
                        ON CREATE SET t.name = row.tname, t.schemaName = row.tschema,
                                      t.qualifiedName = row.tqname, t.nodeType = 'Table'
                        MERGE (sp)-[r:{rel_type}]->(t)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine, r.relationshipOrigin = 'declared_ddl'
                        """,
                        source_file=source_file,
                        rows=op_rows,
                    )
            if trigger_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MERGE (tr:Trigger {id: row.id})
                    SET tr.name = row.name,
                        tr.schemaName = row.schemaName,
                        tr.qualifiedName = row.qualifiedName,
                        tr.tableName = row.tableName,
                        tr.timing = row.timing,
                        tr.events = row.events,
                        tr.systemName = row.sysName,
                        tr.projectName = coalesce($proj, row.sysName),
                        tr.sourceFile = $source_file,
                        tr.startLine = row.startLine,
                        tr.endLine = row.endLine,
                        tr.snippet = row.snippet,
                        tr.extractionMethod = 'cognivex-sql-ddl:1.1',
                        tr.nodeType = 'Trigger'
                    MERGE (t:Table {id: row.tableId})
                    ON CREATE SET t.name = row.tableName, t.schemaName = row.schemaName,
                                  t.qualifiedName = row.qualifiedTable, t.nodeType = 'Table'
                    MERGE (t)-[:HAS_TRIGGER]->(tr)
                    """,
                    source_file=source_file,
                    proj=proj,
                    rows=trigger_rows,
                )
            for rel_type, op_rows in (("READS", trigger_read_rows), ("WRITES", trigger_write_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        UNWIND $rows AS row
                        MATCH (tr:Trigger {{id: row.trId}})
                        MERGE (t:Table {{id: row.tid}})
                        ON CREATE SET t.name = row.tname, t.schemaName = row.tschema,
                                      t.qualifiedName = row.tqname, t.nodeType = 'Table'
                        MERGE (tr)-[r:{rel_type}]->(t)
                        SET r.sourceFile = $source_file, r.startLine = row.startLine, r.relationshipOrigin = 'declared_ddl'
                        """,
                        source_file=source_file,
                        rows=op_rows,
                    )
            tx.commit()

    invalidate_graph_cache()
    return {
        "file": source_file,
        "language": "SQL_DDL",
        "dialect": parsed_sql.get("dialect") or "ansi",
        "status": "ok",
        "counts": {
            "tables": len(table_rows),
            "columns": len(col_rows),
            "foreignKeys": len(fk_rows),
            "views": len(view_rows),
            "procedures": len(proc_rows),
            "triggers": len(trigger_rows),
        },
        "unsupportedStatements": parsed_sql.get("unsupportedStatements") or [],
        "diagnostics": parsed_sql.get("diagnostics") or [],
    }
