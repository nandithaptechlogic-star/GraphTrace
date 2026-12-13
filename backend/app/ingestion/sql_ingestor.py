"""Idempotent Neo4j ingestion for SQL DDL schemas, tables, columns, keys, views, and procedures."""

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
    meta = project_meta or {}

    index_by_table: Dict[str, List[str]] = {}
    for idx in indexes:
        index_by_table.setdefault(idx["table"], []).append(f"{idx['name']}({','.join(idx['columns'])})")

    table_rows = []
    col_rows = []
    for tbl in tables:
        schema_name = (explicit_system or tbl.get("schemaName") or "DATABASE-SCHEMA").upper()
        t_name = tbl["name"]
        t_id = f"table:{t_name}"
        sys_id = f"sys:{schema_name}"
        table_rows.append(
            {
                "id": t_id,
                "name": t_name,
                "schemaName": schema_name,
                "sysId": sys_id,
                "sysName": schema_name,
                "primaryKeys": tbl.get("primaryKeys") or [],
                "indexes": index_by_table.get(t_name, []),
                "constraints": tbl.get("constraints") or [],
                "startLine": tbl.get("startLine"),
                "endLine": tbl.get("endLine"),
            }
        )
        for col in tbl.get("columns") or []:
            col_rows.append(
                {
                    "id": f"col:{t_name}:{col['name']}",
                    "name": col["name"],
                    "tableId": t_id,
                    "tableName": t_name,
                    "dataType": col["dataType"],
                    "nullable": col["nullable"],
                    "isPrimaryKey": col["isPrimaryKey"],
                }
            )

    fk_rows = [
        {
            "srcId": f"table:{fk['sourceTable']}",
            "tgtId": f"table:{fk['targetTable']}",
            "tgtName": fk["targetTable"],
            "constraintName": fk.get("constraintName") or "FK",
            "columns": ",".join(fk.get("columns") or []),
            "targetColumns": ",".join(fk.get("targetColumns") or []),
            "startLine": fk.get("startLine"),
        }
        for fk in fks
    ]

    view_rows = [
        {
            "id": f"view:{v['name']}",
            "name": v["name"],
            "deps": v.get("dependencies") or [],
            "startLine": v.get("startLine"),
            "endLine": v.get("endLine"),
        }
        for v in views
    ]
    view_dep_rows = [
        {"vid": v["id"], "tid": f"table:{dep}", "tname": dep, "startLine": v.get("startLine")}
        for v in view_rows
        for dep in v["deps"]
    ]

    proc_rows = [
        {
            "id": f"sproc:{p['name']}",
            "name": p["name"],
            "startLine": p.get("startLine"),
            "endLine": p.get("endLine"),
        }
        for p in procs
    ]
    proc_read_rows = [
        {"pid": f"sproc:{p['name']}", "tid": f"table:{op['table']}", "tname": op["table"], "startLine": p.get("startLine")}
        for p in procs
        for op in p.get("tableOps") or []
        if op["operation"] == "READS"
    ]
    proc_write_rows = [
        {"pid": f"sproc:{p['name']}", "tid": f"table:{op['table']}", "tname": op["table"], "startLine": p.get("startLine")}
        for p in procs
        for op in p.get("tableOps") or []
        if op["operation"] == "WRITES"
    ]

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
                    SET s.name = row.sysName, s.nodeType = 'System'
                    MERGE (e)-[:HAS_SYSTEM]->(s)
                    MERGE (t:Table {id: row.id})
                    SET t.name = row.name,
                        t.schemaName = row.schemaName,
                        t.systemName = row.sysName,
                        t.primaryKeys = row.primaryKeys,
                        t.indexes = row.indexes,
                        t.constraints = row.constraints,
                        t.sourceFile = $source_file,
                        t.startLine = row.startLine,
                        t.endLine = row.endLine,
                        t.extractionMethod = 'cognivex-sql-ddl:1.0',
                        t.relationshipOrigin = 'declared_ddl',
                        t.projectOrigin = $origin,
                        t.nodeType = 'Table'
                    MERGE (s)-[:CONTAINS]->(t)
                    """,
                    ent_name=enterprise_name,
                    source_file=source_file,
                    origin=meta.get("origin"),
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
                        c.dataType = row.dataType,
                        c.nullable = row.nullable,
                        c.isPrimaryKey = row.isPrimaryKey,
                        c.sourceFile = $source_file,
                        c.extractionMethod = 'cognivex-sql-ddl:1.0',
                        c.nodeType = 'Column'
                    MERGE (t)-[:HAS_COLUMN {relationshipOrigin: 'declared_ddl'}]->(c)
                    """,
                    source_file=source_file,
                    rows=col_rows,
                )

            if fk_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (src:Table {id: row.srcId})
                    MERGE (tgt:Table {id: row.tgtId})
                    ON CREATE SET tgt.name = row.tgtName, tgt.nodeType = 'Table'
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
                    UNWIND $rows AS row
                    MERGE (v:View {id: row.id})
                    SET v.name = row.name,
                        v.sourceFile = $source_file,
                        v.startLine = row.startLine,
                        v.endLine = row.endLine,
                        v.extractionMethod = 'cognivex-sql-ddl:1.0',
                        v.nodeType = 'View'
                    """,
                    source_file=source_file,
                    rows=view_rows,
                )
            if view_dep_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (v:View {id: row.vid})
                    MERGE (t:Table {id: row.tid})
                    ON CREATE SET t.name = row.tname, t.nodeType = 'Table'
                    MERGE (v)-[r:READS]->(t)
                    SET r.sourceFile = $source_file, r.startLine = row.startLine, r.relationshipOrigin = 'declared_ddl'
                    """,
                    source_file=source_file,
                    rows=view_dep_rows,
                )

            if proc_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MERGE (sp:StoredProcedure {id: row.id})
                    SET sp.name = row.name,
                        sp.sourceFile = $source_file,
                        sp.startLine = row.startLine,
                        sp.endLine = row.endLine,
                        sp.extractionMethod = 'cognivex-sql-ddl:1.0',
                        sp.nodeType = 'StoredProcedure'
                    """,
                    source_file=source_file,
                    rows=proc_rows,
                )
            for rel_type, op_rows in (("READS", proc_read_rows), ("WRITES", proc_write_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        UNWIND $rows AS row
                        MATCH (sp:StoredProcedure {{id: row.pid}})
                        MERGE (t:Table {{id: row.tid}})
                        ON CREATE SET t.name = row.tname, t.nodeType = 'Table'
                        MERGE (sp)-[r:{rel_type}]->(t)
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
        "status": "ok",
        "counts": {
            "tables": len(table_rows),
            "columns": len(col_rows),
            "foreignKeys": len(fk_rows),
            "views": len(view_rows),
            "procedures": len(proc_rows),
        },
        "diagnostics": parsed_sql.get("diagnostics") or [],
    }
