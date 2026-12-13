"""Deterministic SQL DDL schema & embedded SQL extractor for enterprise graph ingestion."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _strip_sql_comments(sql: str) -> str:
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\r\n]*", "", no_block)
    return no_line


def _clean_ident(name: str) -> str:
    return name.strip().strip('"`[]').upper()


def _split_top_level_commas(body: str) -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    in_quote: Optional[str] = None
    for ch in body:
        if in_quote:
            buf.append(ch)
            if ch == in_quote:
                in_quote = None
        elif ch in ("'", '"'):
            in_quote = ch
            buf.append(ch)
        elif ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            item = "".join(buf).strip()
            if item:
                parts.append(item)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def extract_sql_table_ops(sql_text: str) -> List[Dict[str, str]]:
    """Extract conservative READS/WRITES table references from SQL DML statements."""
    cleaned = _strip_sql_comments(sql_text)
    ops: List[Dict[str, str]] = []
    seen = set()

    for m in re.finditer(r"\b(?:FROM|JOIN)\s+([A-Za-z0-9_.\"`\[\]]+)", cleaned, flags=re.IGNORECASE):
        tbl = _clean_ident(m.group(1)).split(".")[-1]
        if tbl and tbl not in ("DUAL", "SELECT", "WHERE") and ("READS", tbl) not in seen:
            seen.add(("READS", tbl))
            ops.append({"operation": "READS", "table": tbl})

    for m in re.finditer(
        r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO)\s+([A-Za-z0-9_.\"`\[\]]+)",
        cleaned,
        flags=re.IGNORECASE,
    ):
        tbl = _clean_ident(m.group(1)).split(".")[-1]
        if tbl and ("WRITES", tbl) not in seen:
            seen.add(("WRITES", tbl))
            ops.append({"operation": "WRITES", "table": tbl})

    return ops


def parse_sql_ddl_file(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    """Parse SQL DDL statements (SCHEMA, TABLE, COLUMN, PK, FK, INDEX, VIEW, PROCEDURE)."""
    raw_text = file_path.read_text(encoding="utf-8", errors="replace")
    cleaned = _strip_sql_comments(raw_text)
    src_name = relative_path or file_path.name

    schemas: List[str] = []
    tables: List[Dict[str, Any]] = []
    foreign_keys: List[Dict[str, Any]] = []
    indexes: List[Dict[str, Any]] = []
    views: List[Dict[str, Any]] = []
    procedures: List[Dict[str, Any]] = []
    diagnostics: List[str] = []

    for m in re.finditer(r"\bCREATE\s+SCHEMA\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_\"`\[\]]+)", cleaned, flags=re.IGNORECASE):
        schemas.append(_clean_ident(m.group(1)))

    # CREATE TABLE <name> ( ... )
    table_pattern = re.compile(
        r"\bCREATE\s+(?:GLOBAL\s+TEMPORARY\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`\[\]]+)\s*\(",
        flags=re.IGNORECASE,
    )
    for m in table_pattern.finditer(cleaned):
        raw_tname = m.group(1)
        parts = [_clean_ident(p) for p in raw_tname.split(".")]
        schema_name = parts[0] if len(parts) > 1 else (schemas[-1] if schemas else "DEFAULT")
        table_name = parts[-1]
        start_line = _line_number(cleaned, m.start())

        # Find balanced closing parenthesis for table body
        idx = m.end()
        depth = 1
        in_quote: Optional[str] = None
        while idx < len(cleaned) and depth > 0:
            ch = cleaned[idx]
            if in_quote:
                if ch == in_quote:
                    in_quote = None
            elif ch in ("'", '"'):
                in_quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            idx += 1

        if depth != 0:
            diagnostics.append(f"Unclosed CREATE TABLE definition for {table_name} at line {start_line}")
            continue

        body = cleaned[m.end() : idx - 1]
        end_line = _line_number(cleaned, idx)

        columns: List[Dict[str, Any]] = []
        pk_cols: List[str] = []
        table_constraints: List[str] = []

        for item in _split_top_level_commas(body):
            upper_item = item.upper()
            if re.match(r"^(CONSTRAINT\s+\S+\s+)?PRIMARY\s+KEY\s*\(([^)]+)\)", upper_item):
                pk_match = re.search(r"PRIMARY\s+KEY\s*\(([^)]+)\)", item, flags=re.IGNORECASE)
                if pk_match:
                    for c in pk_match.group(1).split(","):
                        pk_cols.append(_clean_ident(c))
                    table_constraints.append(f"PRIMARY KEY ({pk_match.group(1).strip()})")
                continue

            fk_match = re.search(
                r"(?:CONSTRAINT\s+([A-Za-z0-9_\"`\[\]]+)\s+)?FOREIGN\s+KEY\s*\(([^)]+)\)\s+REFERENCES\s+([A-Za-z0-9_.\"`\[\]]+)(?:\s*\(([^)]+)\))?",
                item,
                flags=re.IGNORECASE,
            )
            if fk_match:
                cname = _clean_ident(fk_match.group(1)) if fk_match.group(1) else None
                src_cols = [_clean_ident(c) for c in fk_match.group(2).split(",")]
                tgt_tbl = _clean_ident(fk_match.group(3)).split(".")[-1]
                tgt_cols = [_clean_ident(c) for c in fk_match.group(4).split(",")] if fk_match.group(4) else []
                foreign_keys.append(
                    {
                        "sourceTable": table_name,
                        "targetTable": tgt_tbl,
                        "constraintName": cname,
                        "columns": src_cols,
                        "targetColumns": tgt_cols,
                        "sourceFile": src_name,
                        "startLine": start_line,
                    }
                )
                continue

            if re.match(r"^(CONSTRAINT|UNIQUE|CHECK|INDEX|KEY)\b", upper_item):
                table_constraints.append(re.sub(r"\s+", " ", item)[:120])
                continue

            # Column definition: <col_name> <data_type...> [NOT NULL] [PRIMARY KEY] [REFERENCES ...]
            col_match = re.match(r"^([A-Za-z0-9_\"`\[\]]+)\s+([A-Za-z0-9_]+(?:\s*\([^)]+\))?)(.*)$", item, flags=re.DOTALL)
            if col_match:
                col_name = _clean_ident(col_match.group(1))
                data_type = re.sub(r"\s+", "", col_match.group(2).upper())
                rest = col_match.group(3)
                is_pk = bool(re.search(r"\bPRIMARY\s+KEY\b", rest, flags=re.IGNORECASE))
                nullable = not bool(re.search(r"\bNOT\s+NULL\b", rest, flags=re.IGNORECASE)) and not is_pk
                if is_pk:
                    pk_cols.append(col_name)

                inline_ref = re.search(r"\bREFERENCES\s+([A-Za-z0-9_.\"`\[\]]+)(?:\s*\(([^)]+)\))?", rest, flags=re.IGNORECASE)
                if inline_ref:
                    tgt_tbl = _clean_ident(inline_ref.group(1)).split(".")[-1]
                    tgt_cols = [_clean_ident(c) for c in inline_ref.group(2).split(",")] if inline_ref.group(2) else []
                    foreign_keys.append(
                        {
                            "sourceTable": table_name,
                            "targetTable": tgt_tbl,
                            "constraintName": None,
                            "columns": [col_name],
                            "targetColumns": tgt_cols,
                            "sourceFile": src_name,
                            "startLine": start_line,
                        }
                    )

                columns.append(
                    {
                        "name": col_name,
                        "dataType": data_type,
                        "nullable": nullable,
                        "isPrimaryKey": is_pk,
                    }
                )

        for col in columns:
            if col["name"] in pk_cols:
                col["isPrimaryKey"] = True
                col["nullable"] = False

        tables.append(
            {
                "name": table_name,
                "schemaName": schema_name,
                "columns": columns,
                "primaryKeys": list(dict.fromkeys(pk_cols)),
                "constraints": table_constraints,
                "sourceFile": src_name,
                "startLine": start_line,
                "endLine": end_line,
            }
        )

    # CREATE [UNIQUE] INDEX <idx> ON <table> (<cols>)
    for m in re.finditer(
        r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_\"`\[\]]+)\s+ON\s+([A-Za-z0-9_.\"`\[\]]+)\s*\(([^)]+)\)",
        cleaned,
        flags=re.IGNORECASE,
    ):
        indexes.append(
            {
                "name": _clean_ident(m.group(1)),
                "table": _clean_ident(m.group(2)).split(".")[-1],
                "columns": [_clean_ident(c) for c in m.group(3).split(",")],
                "startLine": _line_number(cleaned, m.start()),
            }
        )

    # CREATE VIEW <name> AS <select...>
    for m in re.finditer(
        r"\bCREATE\s+(?:OR\s+REPLACE\s+)?VIEW\s+([A-Za-z0-9_.\"`\[\]]+)\s+AS\s+(.*?);",
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        vname = _clean_ident(m.group(1)).split(".")[-1]
        ops = extract_sql_table_ops(m.group(2))
        views.append(
            {
                "name": vname,
                "dependencies": [op["table"] for op in ops if op["operation"] == "READS"],
                "sourceFile": src_name,
                "startLine": _line_number(cleaned, m.start()),
                "endLine": _line_number(cleaned, m.end()),
            }
        )

    # CREATE PROCEDURE <name> ... BEGIN ... END
    for m in re.finditer(
        r"\bCREATE\s+(?:OR\s+REPLACE\s+)?PROCEDURE\s+([A-Za-z0-9_.\"`\[\]]+)\s*\([^)]*\)(.*?)(?:\bEND\b\s*;|\$\$)",
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        pname = _clean_ident(m.group(1)).split(".")[-1]
        ops = extract_sql_table_ops(m.group(2))
        procedures.append(
            {
                "name": pname,
                "tableOps": ops,
                "sourceFile": src_name,
                "startLine": _line_number(cleaned, m.start()),
                "endLine": _line_number(cleaned, m.end()),
            }
        )

    return {
        "status": "ok" if (tables or views or procedures or indexes) else "empty",
        "file": src_name,
        "schemas": schemas,
        "tables": tables,
        "foreignKeys": foreign_keys,
        "indexes": indexes,
        "views": views,
        "procedures": procedures,
        "diagnostics": diagnostics,
    }
