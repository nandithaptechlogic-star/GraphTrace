"""Tokenizer and structured parser for SQL DDL schemas and embedded EXEC SQL blocks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import sqlglot
    from sqlglot import exp as sg_exp
except Exception:  # pragma: no cover
    sqlglot = None
    sg_exp = None


@dataclass
class SqlToken:
    kind: str  # WORD, IDENT, STRING, NUMBER, PUNCT, DOLLAR_BODY
    raw: str
    upper: str
    line: int
    offset: int


def _clean_ident(raw: str) -> str:
    return raw.strip().strip('"`[]').upper()


def _tokenize_sql(sql_text: str) -> List[SqlToken]:
    """Lex SQL text while preserving line numbers and skipping -- and /* */ comments."""
    tokens: List[SqlToken] = []
    n = len(sql_text)
    i = 0
    line = 1

    def _advance_lines(chunk: str) -> int:
        return chunk.count("\n")

    while i < n:
        ch = sql_text[i]
        if ch in (" ", "\t", "\r"):
            i += 1
            continue
        if ch == "\n":
            line += 1
            i += 1
            continue

        # Line comment --
        if ch == "-" and i + 1 < n and sql_text[i + 1] == "-":
            nl = sql_text.find("\n", i)
            if nl == -1:
                break
            line += 1
            i = nl + 1
            continue

        # Block comment /* ... */
        if ch == "/" and i + 1 < n and sql_text[i + 1] == "*":
            end = sql_text.find("*/", i + 2)
            if end == -1:
                break
            line += _advance_lines(sql_text[i : end + 2])
            i = end + 2
            continue

        # Dollar-quoted body (e.g. PostgreSQL $$ ... $$ or $tag$ ... $tag$)
        if ch == "$":
            m_tag = re.match(r"^\$[A-Za-z0-9_]*\$", sql_text[i:])
            if m_tag:
                delim = m_tag.group(0)
                body_start = i + len(delim)
                end = sql_text.find(delim, body_start)
                if end != -1:
                    inner = sql_text[body_start:end]
                    tokens.append(
                        SqlToken(
                            kind="DOLLAR_BODY",
                            raw=inner,
                            upper=inner.upper(),
                            line=line,
                            offset=i,
                        )
                    )
                    line += _advance_lines(sql_text[i : end + len(delim)])
                    i = end + len(delim)
                    continue

        # Single-quoted string literal
        if ch == "'":
            j = i + 1
            while j < n:
                if sql_text[j] == "'":
                    if j + 1 < n and sql_text[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                if sql_text[j] == "\n":
                    line += 1
                j += 1
            raw = sql_text[i:j]
            tokens.append(SqlToken("STRING", raw, raw.upper(), line, i))
            i = j
            continue

        # Quoted or bracketed identifier: "...", `...`, [...]
        if ch in ('"', "`", "["):
            close = "]" if ch == "[" else ch
            j = i + 1
            while j < n and sql_text[j] != close:
                if sql_text[j] == "\n":
                    line += 1
                j += 1
            if j < n:
                j += 1
            raw = sql_text[i:j]
            tokens.append(SqlToken("IDENT", raw, _clean_ident(raw), line, i))
            i = j
            continue

        # Host variable (:WS-VAR in embedded EXEC SQL) or numbers
        if ch.isdigit():
            m_num = re.match(r"^\d+(?:\.\d+)?", sql_text[i:])
            raw = m_num.group(0)
            tokens.append(SqlToken("NUMBER", raw, raw, line, i))
            i += len(raw)
            continue

        if ch.isalpha() or ch == "_":
            m_word = re.match(r"^[A-Za-z_][A-Za-z0-9_$]*", sql_text[i:])
            raw = m_word.group(0)
            tokens.append(SqlToken("WORD", raw, raw.upper(), line, i))
            i += len(raw)
            continue

        tokens.append(SqlToken("PUNCT", ch, ch, line, i))
        i += 1

    return tokens


def _split_statements(tokens: List[SqlToken]) -> List[List[SqlToken]]:
    """Split tokens on top-level semicolons while keeping nested BEGIN/IF/CASE...END blocks intact."""
    stmts: List[List[SqlToken]] = []
    cur: List[SqlToken] = []
    paren_depth = 0
    block_stack: List[str] = []

    ddl_clause_prev = {
        "TABLE", "SCHEMA", "VIEW", "INDEX", "PROCEDURE", "FUNCTION", "COLUMN", "TRIGGER", "EXISTS", "DROP",
    }

    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        cur.append(tok)

        if tok.kind == "PUNCT":
            if tok.raw == "(":
                paren_depth += 1
            elif tok.raw == ")":
                paren_depth = max(0, paren_depth - 1)
            elif tok.raw == ";" and paren_depth == 0 and not block_stack:
                if cur[:-1]:
                    stmts.append(cur[:-1])
                cur = []
            i += 1
            continue

        if tok.kind == "WORD" and paren_depth == 0:
            up = tok.upper
            prev_up = tokens[i - 1].upper if i > 0 else ""
            next_up = tokens[i + 1].upper if i + 1 < n else ""

            if up == "BEGIN" and next_up not in ("WORK", "TRANSACTION", ";"):
                block_stack.append("BEGIN")
            elif up == "CASE":
                block_stack.append("CASE")
            elif up == "IF" and prev_up not in ddl_clause_prev and next_up not in ("NOT", "EXISTS"):
                block_stack.append("IF")
            elif up == "END":
                if next_up in ("IF", "LOOP", "WHILE", "REPEAT", "CASE"):
                    if next_up == "IF" and "IF" in block_stack:
                        # Pop innermost IF
                        for rev in range(len(block_stack) - 1, -1, -1):
                            if block_stack[rev] == "IF":
                                block_stack.pop(rev)
                                break
                    elif next_up == "CASE" and "CASE" in block_stack:
                        for rev in range(len(block_stack) - 1, -1, -1):
                            if block_stack[rev] == "CASE":
                                block_stack.pop(rev)
                                break
                    cur.append(tokens[i + 1])
                    i += 2
                    continue
                if block_stack:
                    block_stack.pop()
        i += 1

    if cur:
        stmts.append(cur)
    return stmts


def _is_ident_tok(tok: SqlToken) -> bool:
    return tok.kind in ("WORD", "IDENT")


def _parse_qualified_name(
    tokens: List[SqlToken],
    pos: int,
    default_schema: str,
) -> Tuple[Optional[str], Optional[str], Optional[str], int, bool]:
    """Parse `<schema>.<name>` or `<name>` starting at `pos`."""
    if pos >= len(tokens) or not _is_ident_tok(tokens[pos]):
        return None, None, None, pos, False

    first = tokens[pos].upper
    if (
        pos + 2 < len(tokens)
        and tokens[pos + 1].kind == "PUNCT"
        and tokens[pos + 1].raw == "."
        and _is_ident_tok(tokens[pos + 2])
    ):
        schema = first
        name = tokens[pos + 2].upper
        # Handle 3-part catalog.schema.table cleanly if present
        if (
            pos + 4 < len(tokens)
            and tokens[pos + 3].kind == "PUNCT"
            and tokens[pos + 3].raw == "."
            and _is_ident_tok(tokens[pos + 4])
        ):
            schema = tokens[pos + 2].upper
            name = tokens[pos + 4].upper
            return schema, name, f"{schema}.{name}", pos + 5, True
        return schema, name, f"{schema}.{name}", pos + 3, True

    schema = default_schema.upper() if default_schema else "DEFAULT"
    return schema, first, f"{schema}.{first}", pos + 1, False


def _find_matching_paren(tokens: List[SqlToken], open_idx: int) -> int:
    depth = 0
    for idx in range(open_idx, len(tokens)):
        if tokens[idx].kind == "PUNCT":
            if tokens[idx].raw == "(":
                depth += 1
            elif tokens[idx].raw == ")":
                depth -= 1
                if depth == 0:
                    return idx
    return -1


def _split_top_level_comma_tokens(tokens: List[SqlToken]) -> List[List[SqlToken]]:
    items: List[List[SqlToken]] = []
    cur: List[SqlToken] = []
    depth = 0
    for tok in tokens:
        if tok.kind == "PUNCT":
            if tok.raw == "(":
                depth += 1
            elif tok.raw == ")":
                depth = max(0, depth - 1)
            elif tok.raw == "," and depth == 0:
                if cur:
                    items.append(cur)
                cur = []
                continue
        cur.append(tok)
    if cur:
        items.append(cur)
    return items


def _collect_cte_names(tokens: List[SqlToken]) -> Set[str]:
    """Identify CTE names in `WITH cte AS (...)` clauses so they aren't treated as physical tables."""
    ctes: Set[str] = set()
    if not tokens or tokens[0].upper != "WITH":
        return ctes
    i = 1
    if i < len(tokens) and tokens[i].upper == "RECURSIVE":
        i += 1
    while i < len(tokens):
        if _is_ident_tok(tokens[i]) and i + 2 < len(tokens) and tokens[i + 1].upper == "AS" and tokens[i + 2].raw == "(":
            ctes.add(tokens[i].upper)
            end_p = _find_matching_paren(tokens, i + 2)
            if end_p == -1:
                break
            i = end_p + 1
            if i < len(tokens) and tokens[i].raw == ",":
                i += 1
                continue
            break
        i += 1
    return ctes


def extract_sql_table_ops(sql_text: str, default_schema: str = "DEFAULT") -> List[Dict[str, Any]]:
    """Extract READS/WRITES table references using SQL tokens and schema qualification."""
    tokens = _tokenize_sql(sql_text)
    return _extract_table_ops_from_tokens(tokens, default_schema=default_schema)


def _extract_table_ops_from_tokens(tokens: List[SqlToken], default_schema: str = "DEFAULT") -> List[Dict[str, Any]]:
    ops: List[Dict[str, Any]] = []
    seen = set()
    cte_names = _collect_cte_names(tokens)

    i = 0
    n = len(tokens)
    while i < n:
        up = tokens[i].upper
        if tokens[i].kind == "DOLLAR_BODY":
            inner_toks = _tokenize_sql(tokens[i].raw)
            for sub_op in _extract_table_ops_from_tokens(inner_toks, default_schema=default_schema):
                key = (sub_op["operation"], sub_op["qualifiedName"])
                if key not in seen:
                    seen.add(key)
                    ops.append(sub_op)
            i += 1
            continue

        if tokens[i].kind == "WORD":
            # Track local CTE definitions anywhere inside subqueries/statements
            if up == "WITH":
                cte_names |= _collect_cte_names(tokens[i:])

            op_kind: Optional[str] = None
            target_pos = i + 1

            if up in ("FROM", "JOIN"):
                # Skip EXTRACT(... FROM ...) or DELETE FROM (handled by DELETE FROM below)
                prev_up = tokens[i - 1].upper if i > 0 else ""
                if prev_up != "DELETE":
                    op_kind = "READS"
            elif up == "UPDATE":
                op_kind = "WRITES"
            elif up in ("INSERT", "MERGE", "DELETE"):
                if target_pos < n and tokens[target_pos].upper in ("INTO", "FROM"):
                    target_pos += 1
                op_kind = "WRITES"

            if op_kind and target_pos < n and tokens[target_pos].raw != "(":
                schema, tbl, qname, next_p, explicit_schema = _parse_qualified_name(
                    tokens, target_pos, default_schema=default_schema
                )
                if tbl and tbl not in ("DUAL", "SELECT", "WHERE") and (explicit_schema or tbl not in cte_names):
                    key = (op_kind, qname)
                    if key not in seen:
                        seen.add(key)
                        ops.append(
                            {
                                "operation": op_kind,
                                "schemaName": schema,
                                "table": tbl,
                                "qualifiedName": qname,
                                "explicitSchema": explicit_schema,
                            }
                        )
                    i = next_p
                    continue
        i += 1

    return ops


def _parse_table_item(
    item: List[SqlToken],
    table_schema: str,
    table_name: str,
    table_qname: str,
    source_file: str,
) -> Tuple[Optional[Dict[str, Any]], List[str], Optional[Dict[str, Any]], Optional[str]]:
    """Parse one item inside CREATE TABLE (...): returns (column, pk_cols, fk, constraint_text)."""
    if not item:
        return None, [], None, None

    line_no = item[0].line
    words_upper = [t.upper for t in item]

    # Table-level PRIMARY KEY constraint
    if words_upper[0] == "PRIMARY" or (len(words_upper) >= 4 and words_upper[0] == "CONSTRAINT" and "PRIMARY" in words_upper[:4]):
        try:
            pk_idx = words_upper.index("PRIMARY")
        except ValueError:
            pk_idx = -1
        if pk_idx != -1 and pk_idx + 2 < len(item) and item[pk_idx + 1].upper == "KEY" and item[pk_idx + 2].raw == "(":
            end_p = _find_matching_paren(item, pk_idx + 2)
            if end_p != -1:
                cols = [t.upper for t in item[pk_idx + 3 : end_p] if _is_ident_tok(t)]
                return None, cols, None, f"PRIMARY KEY ({', '.join(cols)})"

    # Table-level FOREIGN KEY constraint
    if "FOREIGN" in words_upper and "KEY" in words_upper and "REFERENCES" in words_upper:
        cname: Optional[str] = None
        if words_upper[0] == "CONSTRAINT" and len(item) >= 2 and _is_ident_tok(item[1]):
            cname = item[1].upper
        fk_idx = words_upper.index("FOREIGN")
        ref_idx = words_upper.index("REFERENCES")
        src_cols: List[str] = []
        if fk_idx + 2 < ref_idx and item[fk_idx + 2].raw == "(":
            end_fk = _find_matching_paren(item, fk_idx + 2)
            if end_fk != -1:
                src_cols = [t.upper for t in item[fk_idx + 3 : end_fk] if _is_ident_tok(t)]
        t_schema, t_tbl, t_qname, next_p, _explicit = _parse_qualified_name(item, ref_idx + 1, table_schema)
        tgt_cols: List[str] = []
        if next_p < len(item) and item[next_p].raw == "(":
            end_tc = _find_matching_paren(item, next_p)
            if end_tc != -1:
                tgt_cols = [t.upper for t in item[next_p + 1 : end_tc] if _is_ident_tok(t)]
        if t_tbl:
            return (
                None,
                [],
                {
                    "sourceTable": table_name,
                    "sourceSchema": table_schema,
                    "sourceQualifiedName": table_qname,
                    "targetTable": t_tbl,
                    "targetSchema": t_schema,
                    "targetQualifiedName": t_qname,
                    "constraintName": cname,
                    "columns": src_cols,
                    "targetColumns": tgt_cols,
                    "sourceFile": source_file,
                    "startLine": line_no,
                },
                None,
            )

    if words_upper[0] in ("CONSTRAINT", "UNIQUE", "CHECK", "INDEX", "KEY"):
        summary = " ".join(t.raw for t in item)[:120]
        return None, [], None, summary

    # Column definition: <col_name> <type[(...)]> [NOT NULL] [PRIMARY KEY] [REFERENCES ...]
    if not _is_ident_tok(item[0]) or len(item) < 2:
        return None, [], None, None

    col_name = item[0].upper
    end_line_no = item[-1].line
    type_parts = [item[1].upper]
    pos = 2
    if pos < len(item) and item[pos].upper in ("VARYING", "PRECISION") and len(type_parts) == 1:
        type_parts.append(f" {item[pos].upper}")
        pos += 1
    if pos < len(item) and item[pos].raw == "(":
        end_tp = _find_matching_paren(item, pos)
        if end_tp != -1:
            inner = ",".join(t.raw for t in item[pos + 1 : end_tp] if t.raw != ",")
            type_parts.append(f"({inner})")
            pos = end_tp + 1
    if pos < len(item) and item[pos].upper in ("UNSIGNED", "SIGNED", "ZEROFILL"):
        type_parts.append(f" {item[pos].upper}")
        pos += 1
    data_type = "".join(type_parts)

    rest_upper = [t.upper for t in item[pos:]]
    is_pk = any(rest_upper[k] == "PRIMARY" and k + 1 < len(rest_upper) and rest_upper[k + 1] == "KEY" for k in range(len(rest_upper)))
    not_null = any(rest_upper[k] == "NOT" and k + 1 < len(rest_upper) and rest_upper[k + 1] == "NULL" for k in range(len(rest_upper)))
    nullable = not (is_pk or not_null)

    inline_fk = None
    if "REFERENCES" in rest_upper:
        ref_rel_idx = pos + rest_upper.index("REFERENCES")
        t_schema, t_tbl, t_qname, next_p, _exp = _parse_qualified_name(item, ref_rel_idx + 1, table_schema)
        tgt_cols = []
        if next_p < len(item) and item[next_p].raw == "(":
            end_tc = _find_matching_paren(item, next_p)
            if end_tc != -1:
                tgt_cols = [t.upper for t in item[next_p + 1 : end_tc] if _is_ident_tok(t)]
        if t_tbl:
            inline_fk = {
                "sourceTable": table_name,
                "sourceSchema": table_schema,
                "sourceQualifiedName": table_qname,
                "targetTable": t_tbl,
                "targetSchema": t_schema,
                "targetQualifiedName": t_qname,
                "constraintName": None,
                "columns": [col_name],
                "targetColumns": tgt_cols,
                "sourceFile": source_file,
                "startLine": line_no,
            }

    return (
        {
            "name": col_name,
            "dataType": data_type,
            "nullable": nullable,
            "isPrimaryKey": is_pk,
            "tableName": table_name,
            "schemaName": table_schema,
            "qualifiedTable": table_qname,
            "sourceFile": source_file,
            "startLine": line_no,
            "endLine": end_line_no,
        },
        [col_name] if is_pk else [],
        inline_fk,
        None,
    )


def _detect_sql_dialect(raw_text: str) -> Optional[str]:
    low = raw_text.lower()
    if "search_path" in low or "pg_dump" in low or "$$" in raw_text or "::" in raw_text or "serial" in low:
        return "postgres"
    if "auto_increment" in low or "engine=innodb" in low or "`" in raw_text:
        return "mysql"
    if "[dbo]" in low or "nvarchar" in low or re.search(r"^\s*go\s*$", low, re.MULTILINE):
        return "tsql"
    return None


def _extract_alter_fk_via_sqlglot(
    stmt_sql: str,
    dialect: Optional[str],
    default_schema: str,
    source_file: str,
    start_line: int,
) -> Optional[Dict[str, Any]]:
    if sqlglot is None or sg_exp is None:
        return None
    try:
        tree = sqlglot.parse_one(stmt_sql, read=dialect)
    except Exception:
        return None
    if not isinstance(tree, sg_exp.Alter) or not isinstance(tree.this, sg_exp.Table):
        return None
    src_schema = _clean_ident(tree.this.db) if tree.this.db else default_schema
    src_tbl = _clean_ident(tree.this.name)
    src_qname = f"{src_schema}.{src_tbl}"
    for action in tree.args.get("actions") or []:
        fk_node = action if isinstance(action, sg_exp.ForeignKey) else action.find(sg_exp.ForeignKey)
        if fk_node is None:
            continue
        cname = None
        if isinstance(action, sg_exp.AddConstraint):
            c_expr = action.expressions[0] if action.expressions else None
            if isinstance(c_expr, sg_exp.Constraint) and c_expr.this:
                cname = _clean_ident(str(c_expr.this))
        src_cols = [_clean_ident(e.name) for e in (fk_node.expressions or []) if getattr(e, "name", None)]
        ref = fk_node.args.get("reference")
        if isinstance(ref, sg_exp.Reference) and isinstance(ref.this, sg_exp.Schema):
            tgt_tbl_node = ref.this.this
            tgt_cols = [_clean_ident(e.name) for e in (ref.this.expressions or []) if getattr(e, "name", None)]
        elif isinstance(ref, sg_exp.Reference) and isinstance(ref.this, sg_exp.Table):
            tgt_tbl_node = ref.this
            tgt_cols = []
        else:
            continue
        if not isinstance(tgt_tbl_node, sg_exp.Table):
            continue
        tgt_schema = _clean_ident(tgt_tbl_node.db) if tgt_tbl_node.db else src_schema
        tgt_tbl = _clean_ident(tgt_tbl_node.name)
        return {
            "sourceTable": src_tbl,
            "sourceSchema": src_schema,
            "sourceQualifiedName": src_qname,
            "targetTable": tgt_tbl,
            "targetSchema": tgt_schema,
            "targetQualifiedName": f"{tgt_schema}.{tgt_tbl}",
            "constraintName": cname,
            "columns": src_cols,
            "targetColumns": tgt_cols,
            "sourceFile": source_file,
            "startLine": start_line,
        }
    return None


def _extract_view_deps_via_sqlglot(
    stmt_sql: str,
    dialect: Optional[str],
    default_schema: str,
    view_qname: str,
) -> Optional[List[Dict[str, str]]]:
    if sqlglot is None or sg_exp is None:
        return None
    try:
        tree = sqlglot.parse_one(stmt_sql, read=dialect)
    except Exception:
        return None
    if not isinstance(tree, sg_exp.Create) or not tree.expression:
        return None
    cte_names = {_clean_ident(c.alias_or_name) for c in tree.find_all(sg_exp.CTE) if c.alias_or_name}
    deps: List[Dict[str, str]] = []
    seen = set()
    for tbl in tree.expression.find_all(sg_exp.Table):
        tname = _clean_ident(tbl.name)
        if not tname or (not tbl.db and tname in cte_names):
            continue
        tschema = _clean_ident(tbl.db) if tbl.db else default_schema
        tqname = f"{tschema}.{tname}"
        if tqname == view_qname or tqname in seen:
            continue
        seen.add(tqname)
        deps.append(
            {
                "operation": "READS",
                "table": tname,
                "schemaName": tschema,
                "qualifiedName": tqname,
            }
        )
    return deps


def parse_sql_ddl_file(file_path: Path, relative_path: Optional[str] = None) -> Dict[str, Any]:
    """Parse SQL DDL statements with sqlglot AST + schema-qualified object identity."""
    raw_text = file_path.read_text(encoding="utf-8", errors="replace")
    raw_lines = raw_text.splitlines()
    src_name = relative_path or file_path.name
    dialect = _detect_sql_dialect(raw_text)

    def _sql_snippet(s_line: int, e_line: int, max_lines: int = 8) -> Optional[str]:
        if s_line < 1 or s_line > len(raw_lines):
            return None
        stop_line = min(len(raw_lines), e_line, s_line + max_lines - 1)
        return "\n".join(raw_lines[s_line - 1 : stop_line]) or None

    tokens = _tokenize_sql(raw_text)
    statements = _split_statements(tokens)

    schemas: List[str] = []
    tables: List[Dict[str, Any]] = []
    foreign_keys: List[Dict[str, Any]] = []
    indexes: List[Dict[str, Any]] = []
    views: List[Dict[str, Any]] = []
    procedures: List[Dict[str, Any]] = []
    triggers: List[Dict[str, Any]] = []
    unsupported_statements: List[Dict[str, Any]] = []
    diagnostics: List[str] = []

    current_schema = "DEFAULT"

    for stmt in statements:
        if not stmt:
            continue
        ups = [t.upper for t in stmt]
        start_line = stmt[0].line
        end_line = stmt[-1].line
        stmt_sql = " ".join(t.raw for t in stmt)

        # USE <schema> or SET search_path TO <schema>
        if ups[0] == "USE" and len(stmt) >= 2 and _is_ident_tok(stmt[1]):
            current_schema = stmt[1].upper
            if current_schema not in schemas:
                schemas.append(current_schema)
            continue

        if ups[0] == "SET" and len(ups) >= 3 and ups[1] == "SEARCH_PATH":
            cand = next((t.upper for t in stmt[2:] if _is_ident_tok(t) and t.upper not in ("TO", "PUBLIC")), None)
            if cand:
                current_schema = cand
                if current_schema not in schemas:
                    schemas.append(current_schema)
            continue

        # pg_dump COPY ... FROM stdin data blocks
        if ups[0] == "COPY" and "FROM" in ups and "STDIN" in ups:
            diagnostics.append(f"Skipped pg_dump COPY data statement at line {start_line}")
            continue

        if ups[0] == "ALTER" and len(ups) >= 3 and ups[1] == "TABLE":
            fk = _extract_alter_fk_via_sqlglot(stmt_sql, dialect, current_schema, src_name, start_line)
            if fk:
                foreign_keys.append(fk)
            elif "FOREIGN" in ups and "REFERENCES" in ups:
                # Token fallback for vendor ALTER TABLE syntax
                t_schema, t_name, t_qname, next_p, _exp = _parse_qualified_name(stmt, 2, current_schema)
                fk_idx = next((k for k, u in enumerate(ups) if u == "FOREIGN"), -1)
                ref_idx = next((k for k, u in enumerate(ups) if u == "REFERENCES"), -1)
                if t_name and fk_idx != -1 and ref_idx > fk_idx:
                    r_schema, r_name, r_qname, _np, _rexp = _parse_qualified_name(stmt, ref_idx + 1, t_schema)
                    if r_name:
                        foreign_keys.append(
                            {
                                "sourceTable": t_name,
                                "sourceSchema": t_schema,
                                "sourceQualifiedName": t_qname,
                                "targetTable": r_name,
                                "targetSchema": r_schema,
                                "targetQualifiedName": r_qname,
                                "constraintName": None,
                                "columns": [],
                                "targetColumns": [],
                                "sourceFile": src_name,
                                "startLine": start_line,
                            }
                        )
            continue

        if ups[0] != "CREATE":
            if ups[0] in ("GRANT", "REVOKE", "COMMENT", "BEGIN", "COMMIT"):
                continue
            unsupported_statements.append({"keyword": ups[0], "line": start_line, "snippet": stmt_sql[:80]})
            continue

        pos = 1
        while pos < len(stmt) and stmt[pos].upper in ("OR", "REPLACE", "GLOBAL", "TEMPORARY", "UNIQUE"):
            pos += 1
        if pos >= len(stmt):
            continue

        obj_kind = stmt[pos].upper
        pos += 1
        # Optional IF NOT EXISTS
        if pos + 2 < len(stmt) and stmt[pos].upper == "IF" and stmt[pos + 1].upper == "NOT" and stmt[pos + 2].upper == "EXISTS":
            pos += 3

        if obj_kind == "SCHEMA":
            if pos < len(stmt) and _is_ident_tok(stmt[pos]):
                current_schema = stmt[pos].upper
                if current_schema not in schemas:
                    schemas.append(current_schema)
            continue

        if obj_kind == "TABLE":
            t_schema, t_name, t_qname, next_p, _exp = _parse_qualified_name(stmt, pos, current_schema)
            if not t_name or next_p >= len(stmt) or stmt[next_p].raw != "(":
                continue
            end_p = _find_matching_paren(stmt, next_p)
            if end_p == -1:
                diagnostics.append(f"Unclosed CREATE TABLE definition for {t_qname} at line {start_line}")
                continue
            body_items = _split_top_level_comma_tokens(stmt[next_p + 1 : end_p])
            columns: List[Dict[str, Any]] = []
            pk_cols: List[str] = []
            table_constraints: List[str] = []
            for item in body_items:
                col, pks, fk, ctext = _parse_table_item(item, t_schema, t_name, t_qname, src_name)
                if col:
                    col["snippet"] = _sql_snippet(col["startLine"], col["endLine"], max_lines=3)
                    columns.append(col)
                pk_cols.extend(pks)
                if fk:
                    foreign_keys.append(fk)
                if ctext:
                    table_constraints.append(ctext)

            pk_set = set(pk_cols)
            for col in columns:
                if col["name"] in pk_set:
                    col["isPrimaryKey"] = True
                    col["nullable"] = False

            tables.append(
                {
                    "name": t_name,
                    "schemaName": t_schema,
                    "qualifiedName": t_qname,
                    "columns": columns,
                    "primaryKeys": list(dict.fromkeys(pk_cols)),
                    "constraints": table_constraints,
                    "sourceFile": src_name,
                    "startLine": start_line,
                    "endLine": stmt[end_p].line,
                    "snippet": _sql_snippet(start_line, stmt[end_p].line),
                }
            )
            continue

        if obj_kind == "INDEX":
            if pos >= len(stmt) or not _is_ident_tok(stmt[pos]):
                continue
            idx_name = stmt[pos].upper
            on_pos = next((k for k in range(pos + 1, len(stmt)) if stmt[k].upper == "ON"), -1)
            if on_pos == -1:
                continue
            t_schema, t_name, t_qname, next_p, _exp = _parse_qualified_name(stmt, on_pos + 1, current_schema)
            if t_name and next_p < len(stmt) and stmt[next_p].raw == "(":
                end_p = _find_matching_paren(stmt, next_p)
                if end_p != -1:
                    idx_cols = [t.upper for t in stmt[next_p + 1 : end_p] if _is_ident_tok(t)]
                    indexes.append(
                        {
                            "name": idx_name,
                            "table": t_name,
                            "schemaName": t_schema,
                            "qualifiedTable": t_qname,
                            "columns": idx_cols,
                            "startLine": start_line,
                        }
                    )
            continue

        if obj_kind == "VIEW":
            v_schema, v_name, v_qname, next_p, _exp = _parse_qualified_name(stmt, pos, current_schema)
            as_pos = next((k for k in range(next_p, len(stmt)) if stmt[k].upper == "AS"), -1)
            if v_name and as_pos != -1:
                sg_deps = _extract_view_deps_via_sqlglot(stmt_sql, dialect, v_schema, v_qname)
                if sg_deps is not None:
                    deps = sg_deps
                else:
                    body_toks = stmt[as_pos + 1 :]
                    ops = _extract_table_ops_from_tokens(body_toks, default_schema=v_schema)
                    deps = [op for op in ops if op["operation"] == "READS"]
                views.append(
                    {
                        "name": v_name,
                        "schemaName": v_schema,
                        "qualifiedName": v_qname,
                        "dependencies": deps,
                        "sourceFile": src_name,
                        "startLine": start_line,
                        "endLine": end_line,
                        "snippet": _sql_snippet(start_line, end_line),
                    }
                )
            continue

        if obj_kind in ("PROCEDURE", "FUNCTION"):
            sp_schema, sp_name, sp_qname, next_p, _exp = _parse_qualified_name(stmt, pos, current_schema)
            if not sp_name:
                continue
            body_start = next_p
            if body_start < len(stmt) and stmt[body_start].raw == "(":
                end_params = _find_matching_paren(stmt, body_start)
                if end_params != -1:
                    body_start = end_params + 1
            body_toks = stmt[body_start:]
            ops = _extract_table_ops_from_tokens(body_toks, default_schema=sp_schema)
            procedures.append(
                {
                    "name": sp_name,
                    "kind": obj_kind.lower(),
                    "schemaName": sp_schema,
                    "qualifiedName": sp_qname,
                    "tableOps": ops,
                    "sourceFile": src_name,
                    "startLine": start_line,
                    "endLine": end_line,
                    "snippet": _sql_snippet(start_line, end_line),
                }
            )
            continue

        if obj_kind == "TRIGGER":
            tr_schema, tr_name, tr_qname, next_p, _exp = _parse_qualified_name(stmt, pos, current_schema)
            on_pos = next((k for k in range(next_p, len(stmt)) if stmt[k].upper == "ON"), -1)
            if tr_name and on_pos != -1:
                tbl_schema, tbl_name, tbl_qname, after_tbl, _texp = _parse_qualified_name(stmt, on_pos + 1, tr_schema)
                timing = next((u for u in ups[next_p:on_pos] if u in ("BEFORE", "AFTER", "INSTEAD")), "AFTER")
                events = [u for u in ups[next_p:on_pos] if u in ("INSERT", "UPDATE", "DELETE")]
                ops = _extract_table_ops_from_tokens(stmt[after_tbl:], default_schema=tbl_schema)
                triggers.append(
                    {
                        "name": tr_name,
                        "schemaName": tr_schema,
                        "qualifiedName": tr_qname,
                        "table": tbl_name,
                        "tableSchema": tbl_schema,
                        "qualifiedTable": tbl_qname,
                        "timing": timing,
                        "events": events,
                        "tableOps": ops,
                        "sourceFile": src_name,
                        "startLine": start_line,
                        "endLine": end_line,
                        "snippet": _sql_snippet(start_line, end_line),
                    }
                )
            continue

        if obj_kind not in ("SCHEMA", "TABLE", "INDEX"):
            unsupported_statements.append({"keyword": f"CREATE {obj_kind}", "line": start_line, "snippet": stmt_sql[:80]})

    return {
        "status": "ok" if (tables or views or procedures or indexes or triggers or foreign_keys) else "empty",
        "file": src_name,
        "dialect": dialect or "ansi",
        "schemas": schemas,
        "tables": tables,
        "foreignKeys": foreign_keys,
        "indexes": indexes,
        "views": views,
        "procedures": procedures,
        "triggers": triggers,
        "unsupportedStatements": unsupported_statements[:30],
        "diagnostics": diagnostics,
    }
