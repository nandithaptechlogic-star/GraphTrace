"""Read-only MariaDB / MySQL schema-only metadata extractor and Neo4j graph ingestor.

Queries strictly information_schema inside a READ ONLY session; never selects customer data rows,
never alters the source database, and redacts credentials from every error and log path.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import pymysql

from app.db.neo4j_client import Neo4jManager
from app.db.schema import ensure_schema
from app.graph.queries import invalidate_graph_cache
from app.ingestion.sql_parser import extract_sql_table_ops


class MariaDBIngestionError(ValueError):
    """Raised when MariaDB read-only introspection fails validation or connectivity."""


def _redact_secret(text: str, password: Optional[str]) -> str:
    if not password:
        return text
    return text.replace(password, "***")


def ingest_mariadb_schema(
    db: Neo4jManager,
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
    system_name: Optional[str] = None,
    enterprise_name: str = "COGNIVEX-ENTERPRISE",
) -> Dict[str, Any]:
    clean_db = database.strip()
    if not clean_db or not re.match(r"^[A-Za-z0-9_$-]+$", clean_db):
        raise MariaDBIngestionError("Invalid database name.")
    if not host.strip() or not user.strip():
        raise MariaDBIngestionError("Host and username are required for MariaDB schema inspection.")

    proj = (system_name or f"{clean_db}-DATABASE").strip().upper()
    db_upper = clean_db.upper()
    sys_id = f"sys:{proj}"

    conn = None
    try:
        conn = pymysql.connect(
            host=host.strip(),
            port=int(port),
            user=user.strip(),
            password=password,
            database=clean_db,
            connect_timeout=8,
            read_timeout=15,
            charset="utf8mb4",
            autocommit=True,
            cursorclass=pymysql.cursors.DictCursor,
        )
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute("START TRANSACTION READ ONLY")

            cur.execute(
                """
                SELECT TABLE_NAME, TABLE_TYPE, ENGINE, TABLE_ROWS, AUTO_INCREMENT, TABLE_COMMENT
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA = %s
                ORDER BY TABLE_NAME
                """,
                (clean_db,),
            )
            raw_tables = cur.fetchall()

            cur.execute(
                """
                SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY,
                       COLUMN_DEFAULT, EXTRA, ORDINAL_POSITION
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = %s
                ORDER BY TABLE_NAME, ORDINAL_POSITION
                """,
                (clean_db,),
            )
            raw_cols = cur.fetchall()

            cur.execute(
                """
                SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, COLUMN_NAME, SEQ_IN_INDEX
                FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = %s
                ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
                """,
                (clean_db,),
            )
            raw_idx = cur.fetchall()

            cur.execute(
                """
                SELECT tc.CONSTRAINT_NAME, tc.CONSTRAINT_TYPE, kcu.TABLE_NAME, kcu.COLUMN_NAME,
                       kcu.REFERENCED_TABLE_NAME, kcu.REFERENCED_COLUMN_NAME,
                       rc.UPDATE_RULE, rc.DELETE_RULE
                FROM information_schema.TABLE_CONSTRAINTS tc
                JOIN information_schema.KEY_COLUMN_USAGE kcu
                  ON tc.CONSTRAINT_SCHEMA = kcu.CONSTRAINT_SCHEMA
                 AND tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
                 AND tc.TABLE_NAME = kcu.TABLE_NAME
                LEFT JOIN information_schema.REFERENTIAL_CONSTRAINTS rc
                  ON rc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
                 AND rc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
                 AND rc.TABLE_NAME = tc.TABLE_NAME
                WHERE tc.TABLE_SCHEMA = %s
                ORDER BY kcu.TABLE_NAME, tc.CONSTRAINT_NAME, kcu.ORDINAL_POSITION
                """,
                (clean_db,),
            )
            raw_constraints = cur.fetchall()

            cur.execute(
                """
                SELECT TABLE_NAME, VIEW_DEFINITION, CHECK_OPTION, IS_UPDATABLE
                FROM information_schema.VIEWS
                WHERE TABLE_SCHEMA = %s
                ORDER BY TABLE_NAME
                """,
                (clean_db,),
            )
            raw_views = cur.fetchall()

            cur.execute(
                """
                SELECT ROUTINE_NAME, ROUTINE_TYPE, DATA_TYPE, ROUTINE_DEFINITION, PARAMETER_STYLE
                FROM information_schema.ROUTINES
                WHERE ROUTINE_SCHEMA = %s
                ORDER BY ROUTINE_NAME
                """,
                (clean_db,),
            )
            raw_routines = cur.fetchall()

            cur.execute(
                """
                SELECT TRIGGER_NAME, EVENT_MANIPULATION, ACTION_TIMING, EVENT_OBJECT_TABLE,
                       ACTION_STATEMENT
                FROM information_schema.TRIGGERS
                WHERE TRIGGER_SCHEMA = %s
                ORDER BY TRIGGER_NAME
                """,
                (clean_db,),
            )
            raw_triggers = cur.fetchall()
            conn.commit()
    except pymysql.MySQLError as exc:
        raise MariaDBIngestionError(_redact_secret(f"MariaDB connection/inspection failed: {exc}", password)) from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    ensure_schema(db)

    base_tables = [t for t in raw_tables if str(t.get("TABLE_TYPE")).upper() == "BASE TABLE"]
    known_table_names = {str(t["TABLE_NAME"]).upper() for t in base_tables}

    # Index lookup by table
    idx_map: Dict[str, Dict[str, List[str]]] = {}
    unique_cols: Dict[str, set] = {}
    for r in raw_idx:
        tname = str(r["TABLE_NAME"]).upper()
        iname = str(r["INDEX_NAME"])
        cname = str(r["COLUMN_NAME"]).upper()
        idx_map.setdefault(tname, {}).setdefault(iname, []).append(cname)
        if int(r.get("NON_UNIQUE", 1)) == 0:
            unique_cols.setdefault(tname, set()).add(cname)

    # Constraints & declared FKs
    pks_by_table: Dict[str, List[str]] = {}
    constraints_by_table: Dict[str, List[str]] = {}
    fk_rows: List[Dict[str, Any]] = []
    fk_seen = set()

    for c in raw_constraints:
        tname = str(c["TABLE_NAME"]).upper()
        ctype = str(c["CONSTRAINT_TYPE"]).upper()
        cname = str(c["CONSTRAINT_NAME"])
        col = str(c["COLUMN_NAME"]).upper()
        if ctype == "PRIMARY KEY":
            pks_by_table.setdefault(tname, []).append(col)
        elif ctype == "UNIQUE":
            unique_cols.setdefault(tname, set()).add(col)
            constraints_by_table.setdefault(tname, []).append(f"UNIQUE:{cname}({col})")
        elif ctype == "FOREIGN KEY" and c.get("REFERENCED_TABLE_NAME"):
            tgt_name = str(c["REFERENCED_TABLE_NAME"]).upper()
            tgt_col = str(c.get("REFERENCED_COLUMN_NAME") or "").upper()
            constraints_by_table.setdefault(tname, []).append(f"FK:{cname}({col}->{tgt_name}.{tgt_col})")
            fk_key = (tname, cname, col, tgt_name, tgt_col)
            if fk_key not in fk_seen:
                fk_seen.add(fk_key)
                fk_rows.append(
                    {
                        "srcId": f"table:{proj}:{db_upper}.{tname}",
                        "tgtId": f"table:{proj}:{db_upper}.{tgt_name}",
                        "constraintName": cname,
                        "columns": col,
                        "targetColumns": tgt_col,
                        "updateRule": c.get("UPDATE_RULE"),
                        "deleteRule": c.get("DELETE_RULE"),
                    }
                )

    table_rows: List[Dict[str, Any]] = []
    for t in base_tables:
        tname = str(t["TABLE_NAME"]).upper()
        qname = f"{db_upper}.{tname}"
        t_indexes = [f"{iname}({','.join(cols)})" for iname, cols in idx_map.get(tname, {}).items()]
        table_rows.append(
            {
                "id": f"table:{proj}:{qname}",
                "name": tname,
                "schemaName": db_upper,
                "qualifiedName": qname,
                "engine": t.get("ENGINE"),
                "approxRows": int(t["TABLE_ROWS"]) if t.get("TABLE_ROWS") is not None else None,
                "autoIncrement": int(t["AUTO_INCREMENT"]) if t.get("AUTO_INCREMENT") is not None else None,
                "primaryKeys": pks_by_table.get(tname, []),
                "indexes": t_indexes,
                "constraints": constraints_by_table.get(tname, []),
                "sourceFile": f"mariadb://{clean_db}/{t['TABLE_NAME']}",
            }
        )

    col_rows: List[Dict[str, Any]] = []
    for col in raw_cols:
        tname = str(col["TABLE_NAME"]).upper()
        if tname not in known_table_names:
            continue
        cname = str(col["COLUMN_NAME"]).upper()
        qname = f"{db_upper}.{tname}"
        extra = str(col.get("EXTRA") or "")
        col_rows.append(
            {
                "id": f"col:{proj}:{qname}:{cname}",
                "tableId": f"table:{proj}:{qname}",
                "name": cname,
                "tableName": tname,
                "schemaName": db_upper,
                "qualifiedTable": qname,
                "dataType": str(col.get("COLUMN_TYPE") or "").upper(),
                "nullable": str(col.get("IS_NULLABLE") or "YES").upper() == "YES",
                "isPrimaryKey": str(col.get("COLUMN_KEY") or "").upper() == "PRI" or cname in pks_by_table.get(tname, []),
                "isUnique": str(col.get("COLUMN_KEY") or "").upper() == "UNI" or cname in unique_cols.get(tname, set()),
                "isAutoIncrement": "auto_increment" in extra.lower(),
                "extra": extra or None,
                "defaultValue": str(col["COLUMN_DEFAULT"]) if col.get("COLUMN_DEFAULT") is not None else None,
                "sourceFile": f"mariadb://{clean_db}/{col['TABLE_NAME']}",
            }
        )

    view_rows: List[Dict[str, Any]] = []
    view_dep_rows: List[Dict[str, Any]] = []
    for v in raw_views:
        vname = str(v["TABLE_NAME"]).upper()
        vqname = f"{db_upper}.{vname}"
        vid = f"view:{proj}:{vqname}"
        vdef = str(v.get("VIEW_DEFINITION") or "")
        view_rows.append(
            {
                "id": vid,
                "name": vname,
                "schemaName": db_upper,
                "qualifiedName": vqname,
                "snippet": vdef[:2000],
                "sourceFile": f"mariadb://{clean_db}/view/{v['TABLE_NAME']}",
            }
        )
        for op in extract_sql_table_ops(vdef):
            tname = str(op["table"]).upper()
            if tname in known_table_names:
                view_dep_rows.append(
                    {"vid": vid, "tid": f"table:{proj}:{db_upper}.{tname}", "sourceFile": f"mariadb://{clean_db}/view/{v['TABLE_NAME']}"}
                )

    proc_rows: List[Dict[str, Any]] = []
    proc_read_rows: List[Dict[str, Any]] = []
    proc_write_rows: List[Dict[str, Any]] = []
    for r in raw_routines:
        rname = str(r["ROUTINE_NAME"]).upper()
        rqname = f"{db_upper}.{rname}"
        pid = f"sproc:{proj}:{rqname}"
        rdef = str(r.get("ROUTINE_DEFINITION") or "")
        proc_rows.append(
            {
                "id": pid,
                "name": rname,
                "routineType": str(r.get("ROUTINE_TYPE") or "PROCEDURE").upper(),
                "returnType": str(r.get("DATA_TYPE") or "") or None,
                "schemaName": db_upper,
                "qualifiedName": rqname,
                "snippet": rdef[:2000],
                "sourceFile": f"mariadb://{clean_db}/routine/{r['ROUTINE_NAME']}",
            }
        )
        for op in extract_sql_table_ops(rdef):
            tname = str(op["table"]).upper()
            if tname in known_table_names:
                item = {"pid": pid, "tid": f"table:{proj}:{db_upper}.{tname}", "sourceFile": f"mariadb://{clean_db}/routine/{r['ROUTINE_NAME']}"}
                if op["operation"] == "READS":
                    proc_read_rows.append(item)
                else:
                    proc_write_rows.append(item)

    trig_rows: List[Dict[str, Any]] = []
    trig_read_rows: List[Dict[str, Any]] = []
    trig_write_rows: List[Dict[str, Any]] = []
    for tr in raw_triggers:
        trname = str(tr["TRIGGER_NAME"]).upper()
        tgt_tbl = str(tr["EVENT_OBJECT_TABLE"]).upper()
        trq = f"{db_upper}.{trname}"
        trid = f"trig:{proj}:{trq}"
        stmt = str(tr.get("ACTION_STATEMENT") or "")
        trig_rows.append(
            {
                "id": trid,
                "name": trname,
                "qualifiedName": trq,
                "schemaName": db_upper,
                "targetTableId": f"table:{proj}:{db_upper}.{tgt_tbl}",
                "targetTableName": tgt_tbl,
                "event": str(tr.get("EVENT_MANIPULATION") or "").upper(),
                "timing": str(tr.get("ACTION_TIMING") or "").upper(),
                "snippet": stmt[:2000],
                "sourceFile": f"mariadb://{clean_db}/trigger/{tr['TRIGGER_NAME']}",
            }
        )
        for op in extract_sql_table_ops(stmt):
            tname = str(op["table"]).upper()
            if tname in known_table_names:
                item = {"trid": trid, "tid": f"table:{proj}:{db_upper}.{tname}", "sourceFile": f"mariadb://{clean_db}/trigger/{tr['TRIGGER_NAME']}"}
                if op["operation"] == "READS":
                    trig_read_rows.append(item)
                else:
                    trig_write_rows.append(item)

    with db.write_session() as session:
        with session.begin_transaction() as tx:
            tx.run(
                """
                MERGE (e:Enterprise {id: 'enterprise:default'})
                SET e.name = $ent_name, e.nodeType = 'Enterprise'
                MERGE (s:System {id: $sys_id})
                SET s.name = $proj, s.projectName = $proj, s.nodeType = 'System',
                    s.origin = 'mariadb_schema', s.databaseName = $db_upper
                MERGE (e)-[:HAS_SYSTEM]->(s)
                """,
                ent_name=enterprise_name,
                sys_id=sys_id,
                proj=proj,
                db_upper=db_upper,
            )

            if table_rows:
                tx.run(
                    """
                    MATCH (s:System {id: $sys_id})
                    UNWIND $rows AS row
                    MERGE (t:Table {id: row.id})
                    SET t.name = row.name,
                        t.schemaName = row.schemaName,
                        t.qualifiedName = row.qualifiedName,
                        t.systemName = $proj,
                        t.projectName = $proj,
                        t.engine = row.engine,
                        t.approxRows = row.approxRows,
                        t.autoIncrement = row.autoIncrement,
                        t.primaryKeys = row.primaryKeys,
                        t.indexes = row.indexes,
                        t.constraints = row.constraints,
                        t.sourceFile = row.sourceFile,
                        t.startLine = 1,
                        t.extractionMethod = 'mariadb-information-schema:1.0',
                        t.relationshipOrigin = 'declared_schema',
                        t.nodeType = 'Table'
                    MERGE (s)-[:CONTAINS]->(t)
                    """,
                    sys_id=sys_id,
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
                        c.projectName = $proj,
                        c.systemName = $proj,
                        c.dataType = row.dataType,
                        c.nullable = row.nullable,
                        c.isPrimaryKey = row.isPrimaryKey,
                        c.isUnique = row.isUnique,
                        c.isAutoIncrement = row.isAutoIncrement,
                        c.extra = row.extra,
                        c.defaultValue = row.defaultValue,
                        c.sourceFile = row.sourceFile,
                        c.extractionMethod = 'mariadb-information-schema:1.0',
                        c.nodeType = 'Column'
                    MERGE (t)-[:HAS_COLUMN {relationshipOrigin: 'declared_schema'}]->(c)
                    """,
                    proj=proj,
                    rows=col_rows,
                )

            if fk_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (src:Table {id: row.srcId}), (tgt:Table {id: row.tgtId})
                    MERGE (src)-[r:REFERENCES {constraintName: row.constraintName, columns: row.columns}]->(tgt)
                    SET r.targetColumns = row.targetColumns,
                        r.updateRule = row.updateRule,
                        r.deleteRule = row.deleteRule,
                        r.relationshipOrigin = 'declared_fk'
                    """,
                    rows=fk_rows,
                )

            if view_rows:
                tx.run(
                    """
                    MATCH (s:System {id: $sys_id})
                    UNWIND $rows AS row
                    MERGE (v:View {id: row.id})
                    SET v.name = row.name,
                        v.schemaName = row.schemaName,
                        v.qualifiedName = row.qualifiedName,
                        v.systemName = $proj,
                        v.projectName = $proj,
                        v.snippet = row.snippet,
                        v.sourceFile = row.sourceFile,
                        v.startLine = 1,
                        v.extractionMethod = 'mariadb-information-schema:1.0',
                        v.nodeType = 'View'
                    MERGE (s)-[:CONTAINS]->(v)
                    """,
                    sys_id=sys_id,
                    proj=proj,
                    rows=view_rows,
                )
            if view_dep_rows:
                tx.run(
                    """
                    UNWIND $rows AS row
                    MATCH (v:View {id: row.vid}), (t:Table {id: row.tid})
                    MERGE (v)-[r:READS]->(t)
                    SET r.sourceFile = row.sourceFile, r.relationshipOrigin = 'view_definition_sql'
                    """,
                    rows=view_dep_rows,
                )

            if proc_rows:
                tx.run(
                    """
                    MATCH (s:System {id: $sys_id})
                    UNWIND $rows AS row
                    MERGE (sp:StoredProcedure {id: row.id})
                    SET sp.name = row.name,
                        sp.routineType = row.routineType,
                        sp.returnType = row.returnType,
                        sp.schemaName = row.schemaName,
                        sp.qualifiedName = row.qualifiedName,
                        sp.systemName = $proj,
                        sp.projectName = $proj,
                        sp.snippet = row.snippet,
                        sp.sourceFile = row.sourceFile,
                        sp.startLine = 1,
                        sp.extractionMethod = 'mariadb-information-schema:1.0',
                        sp.nodeType = 'StoredProcedure'
                    MERGE (s)-[:CONTAINS]->(sp)
                    """,
                    sys_id=sys_id,
                    proj=proj,
                    rows=proc_rows,
                )
            for rel_type, op_rows in (("READS", proc_read_rows), ("WRITES", proc_write_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        UNWIND $rows AS row
                        MATCH (sp:StoredProcedure {{id: row.pid}}), (t:Table {{id: row.tid}})
                        MERGE (sp)-[r:{rel_type}]->(t)
                        SET r.sourceFile = row.sourceFile, r.relationshipOrigin = 'routine_definition_sql'
                        """,
                        rows=op_rows,
                    )

            if trig_rows:
                tx.run(
                    """
                    MATCH (s:System {id: $sys_id})
                    UNWIND $rows AS row
                    MATCH (t:Table {id: row.targetTableId})
                    MERGE (tr:Trigger {id: row.id})
                    SET tr.name = row.name,
                        tr.qualifiedName = row.qualifiedName,
                        tr.schemaName = row.schemaName,
                        tr.targetTable = row.targetTableName,
                        tr.event = row.event,
                        tr.timing = row.timing,
                        tr.systemName = $proj,
                        tr.projectName = $proj,
                        tr.snippet = row.snippet,
                        tr.sourceFile = row.sourceFile,
                        tr.startLine = 1,
                        tr.extractionMethod = 'mariadb-information-schema:1.0',
                        tr.nodeType = 'Trigger'
                    MERGE (s)-[:CONTAINS]->(tr)
                    MERGE (t)-[hr:HAS_TRIGGER {timing: row.timing, event: row.event}]->(tr)
                    SET hr.sourceFile = row.sourceFile, hr.relationshipOrigin = 'declared_trigger'
                    """,
                    sys_id=sys_id,
                    proj=proj,
                    rows=trig_rows,
                )
            for rel_type, op_rows in (("READS", trig_read_rows), ("WRITES", trig_write_rows)):
                if op_rows:
                    tx.run(
                        f"""
                        UNWIND $rows AS row
                        MATCH (tr:Trigger {{id: row.trid}}), (t:Table {{id: row.tid}})
                        MERGE (tr)-[r:{rel_type}]->(t)
                        SET r.sourceFile = row.sourceFile, r.relationshipOrigin = 'trigger_definition_sql'
                        """,
                        rows=op_rows,
                    )
            tx.commit()

    invalidate_graph_cache()
    counts = {
        "tables": len(table_rows),
        "columns": len(col_rows),
        "foreignKeys": len(fk_rows),
        "views": len(view_rows),
        "procedures": len(proc_rows),
        "triggers": len(trig_rows),
        "indexes": sum(len(v) for v in idx_map.values()),
    }
    return {
        "origin": "mariadb_schema",
        "project": proj,
        "database": clean_db,
        "status": "ok",
        "processed": 1,
        "succeeded": 1,
        "failed": 0,
        "counts": counts,
        "results": [
            {
                "file": f"mariadb://{clean_db}",
                "relativePath": clean_db,
                "language": "MariaDB_Schema",
                "status": "ok",
                "counts": counts,
            }
        ],
    }
