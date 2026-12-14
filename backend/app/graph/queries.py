"""Approved, parameterized, bounded read-only Cypher query service with pagination and caching."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from neo4j.exceptions import Neo4jError

from app.config import Settings
from app.db.neo4j_client import Neo4jManager

ABSTRACTION_LEVELS = ("enterprise", "system", "program", "section", "paragraph", "variable")
VALID_NODE_TYPES = {
    "Enterprise", "System", "Application", "Program", "Section", "Paragraph",
    "Function", "Class", "Module", "Copybook", "Variable", "DynamicCallTarget",
    "File", "Table", "Column", "View", "StoredProcedure", "Trigger", "Endpoint",
    "BusinessRule", "Rule",
}
VALID_REL_TYPES = {
    "HAS_SYSTEM", "CONTAINS_PROGRAM", "CONTAINS", "DEFINES", "CHILD_OF",
    "CALLS", "DYNAMIC_CALLS", "PERFORMS", "READS", "WRITES", "USES", "APPLIES",
    "INCLUDES", "REFERENCES", "HAS_COLUMN", "IMPORTS", "EXPOSES", "HAS_TRIGGER", "TESTS",
}

_CACHE_LOCK = threading.Lock()
_CACHE: Dict[Tuple[Any, ...], Tuple[float, Any]] = {}
_CACHE_TTL_SEC = 20.0


def invalidate_graph_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _cache_get(key: Tuple[Any, ...]) -> Optional[Any]:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry and now - entry[0] < _CACHE_TTL_SEC:
            return entry[1]
        if entry:
            _CACHE.pop(key, None)
    return None


def _cache_set(key: Tuple[Any, ...], value: Any) -> Any:
    with _CACHE_LOCK:
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[key] = (time.monotonic(), value)
    return value


def _serialize_node(node: Any, include_heavy: bool = False) -> Dict[str, Any]:
    raw_props = dict(node)
    labels = list(node.labels) if hasattr(node, "labels") else []
    node_type = raw_props.get("nodeType") or (labels[0] if labels else "Unknown")
    node_id = raw_props.get("id") or getattr(node, "element_id", "")

    if include_heavy:
        props = raw_props
    else:
        # Strip multi-line source snippets from list/graph payloads to keep large subgraphs compact.
        props = {k: v for k, v in raw_props.items() if k != "snippet"}

    return {
        "id": node_id,
        "label": raw_props.get("name") or raw_props.get("programId") or raw_props.get("title") or str(node_id),
        "nodeType": node_type,
        "properties": props,
    }


def _serialize_rel(rel: Any) -> Dict[str, Any]:
    props = dict(rel)
    start_id = (
        (rel.start_node.get("id") or getattr(rel.start_node, "element_id", None))
        if hasattr(rel, "start_node") and rel.start_node
        else None
    )
    end_id = (
        (rel.end_node.get("id") or getattr(rel.end_node, "element_id", None))
        if hasattr(rel, "end_node") and rel.end_node
        else None
    )
    rel_type = rel.type if hasattr(rel, "type") else "RELATED"
    edge_id = f"{start_id}->{rel_type}->{end_id}"
    return {
        "id": edge_id,
        "source": start_id,
        "target": end_id,
        "type": rel_type,
        "properties": props,
    }


def _encode_cursor(sort_key: str, anchor_id: str) -> str:
    raw = json.dumps({"k": sort_key, "id": anchor_id}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: Optional[str]) -> Optional[Tuple[str, str]]:
    if not cursor or not cursor.strip():
        return None
    try:
        padded = cursor.strip() + "=" * (-len(cursor.strip()) % 4)
        obj = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if isinstance(obj, dict) and "k" in obj and "id" in obj:
            return str(obj["k"]), str(obj["id"])
    except Exception as exc:
        raise ValueError("Invalid pagination cursor.") from exc
    raise ValueError("Invalid pagination cursor.")


def _normalize_filter_types(
    node_types: Optional[List[str]],
    rel_types: Optional[List[str]],
) -> Tuple[List[str], List[str]]:
    nt = sorted({t for t in (node_types or []) if t in VALID_NODE_TYPES})
    rt = sorted({r for r in (rel_types or []) if r in VALID_REL_TYPES})
    return nt, rt


def _collect_subgraph(
    rows: List[Dict[str, Any]],
    max_nodes: int,
    allowed_node_types: Optional[List[str]] = None,
    allowed_rel_types: Optional[List[str]] = None,
) -> Dict[str, Any]:
    nodes_map: Dict[str, Dict[str, Any]] = {}
    edges_map: Dict[str, Dict[str, Any]] = {}
    overflow = False
    nt_set = set(allowed_node_types) if allowed_node_types else None
    rt_set = set(allowed_rel_types) if allowed_rel_types else None

    for row in rows:
        for key, val in row.items():
            if val is None or key in ("sortKey", "anchorId"):
                continue
            if hasattr(val, "labels"):
                sn = _serialize_node(val, include_heavy=False)
                if nt_set and sn["nodeType"] not in nt_set:
                    continue
                if sn["id"]:
                    if sn["id"] in nodes_map:
                        continue
                    if len(nodes_map) < max_nodes:
                        nodes_map[sn["id"]] = sn
                    else:
                        overflow = True
            elif hasattr(val, "type") and hasattr(val, "start_node"):
                sr = _serialize_rel(val)
                if rt_set and sr["type"] not in rt_set:
                    continue
                if sr["source"] and sr["target"]:
                    edges_map[sr["id"]] = sr
            elif isinstance(val, list):
                for item in val:
                    if hasattr(item, "labels"):
                        sn = _serialize_node(item, include_heavy=False)
                        if nt_set and sn["nodeType"] not in nt_set:
                            continue
                        if sn["id"]:
                            if sn["id"] in nodes_map:
                                continue
                            if len(nodes_map) < max_nodes:
                                nodes_map[sn["id"]] = sn
                            else:
                                overflow = True

    bounded_edges = [
        e for e in edges_map.values() if e["source"] in nodes_map and e["target"] in nodes_map
    ]
    return {
        "nodes": list(nodes_map.values()),
        "edges": bounded_edges,
        "truncated": overflow or len(nodes_map) >= max_nodes,
    }


def get_graph_stats(db: Neo4jManager, project: Optional[str] = None) -> Dict[str, Any]:
    proj = project.strip().upper() if project and project.strip() else None
    cached = _cache_get(("stats", proj))
    if cached is not None:
        return cached
    if proj:
        node_rows = db.run_read(
            """
            MATCH (n)
            WHERE toUpper(coalesce(n.projectName, '')) = $proj
               OR toUpper(coalesce(n.systemName, '')) = $proj
            RETURN coalesce(n.nodeType, labels(n)[0]) AS nodeType, count(n) AS count
            ORDER BY count DESC
            """,
            {"proj": proj},
        )
        rel_rows = db.run_read(
            """
            MATCH (a)-[r]->(b)
            WHERE (toUpper(coalesce(a.projectName, '')) = $proj OR toUpper(coalesce(a.systemName, '')) = $proj)
              AND (toUpper(coalesce(b.projectName, '')) = $proj OR toUpper(coalesce(b.systemName, '')) = $proj)
            RETURN type(r) AS relType, count(r) AS count
            ORDER BY count DESC
            """,
            {"proj": proj},
        )
    else:
        node_rows = db.run_read(
            "MATCH (n) RETURN coalesce(n.nodeType, labels(n)[0]) AS nodeType, count(n) AS count ORDER BY count DESC"
        )
        rel_rows = db.run_read(
            "MATCH ()-[r]->() RETURN type(r) AS relType, count(r) AS count ORDER BY count DESC"
        )
    total_nodes = sum(r["count"] for r in node_rows)
    total_edges = sum(r["count"] for r in rel_rows)
    return _cache_set(
        ("stats", proj),
        {
            "totalNodes": total_nodes,
            "totalEdges": total_edges,
            "isEmpty": total_nodes == 0,
            "project": proj,
            "nodesByType": {r["nodeType"]: r["count"] for r in node_rows},
            "edgesByType": {r["relType"]: r["count"] for r in rel_rows},
        },
    )


def get_overview_subgraph(
    db: Neo4jManager,
    settings: Settings,
    level: str = "system",
    limit: int = 120,
    offset: int = 0,
    program_id: Optional[str] = None,
    system_id: Optional[str] = None,
    node_types: Optional[List[str]] = None,
    rel_types: Optional[List[str]] = None,
    cursor: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a clean, server-filtered, cursor/offset-paginated, level-scoped subgraph."""
    lvl = level.lower()
    if lvl not in ABSTRACTION_LEVELS:
        raise ValueError(f"Unsupported abstraction level '{level}'. Expected one of {ABSTRACTION_LEVELS}.")

    capped_limit = max(10, min(limit, settings.graph_max_nodes))
    safe_offset = max(0, offset)
    prog_filter = program_id.strip().upper() if program_id else None
    sys_filter = system_id.strip().upper() if system_id else None
    nt_filter, rt_filter = _normalize_filter_types(node_types, rel_types)
    decoded_cursor = _decode_cursor(cursor)
    cursor_key = decoded_cursor[0] if decoded_cursor else None
    cursor_id = decoded_cursor[1] if decoded_cursor else None
    effective_skip = 0 if decoded_cursor else safe_offset

    cache_key = (
        "overview",
        lvl,
        capped_limit,
        effective_skip,
        prog_filter,
        sys_filter,
        tuple(nt_filter),
        tuple(rt_filter),
        cursor_key,
        cursor_id,
    )
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    # Fetch +1 row to detect whether additional pages exist beyond limit
    query_limit = capped_limit + 1
    common_params = {
        "sys": sys_filter,
        "prog": prog_filter,
        "node_types": nt_filter,
        "rel_types": rt_filter,
        "cursorKey": cursor_key,
        "cursorId": cursor_id,
        "offset": effective_skip,
        "limit": query_limit,
    }

    if lvl == "enterprise":
        rows = db.run_read(
            """
            MATCH (e:Enterprise)-[r:HAS_SYSTEM]->(s:System)
            WHERE ($sys IS NULL OR toUpper(coalesce(s.projectName, '')) = $sys OR toUpper(coalesce(s.name, '')) = $sys)
              AND (size($node_types) = 0 OR coalesce(s.nodeType, labels(s)[0]) IN $node_types OR coalesce(e.nodeType, labels(e)[0]) IN $node_types)
              AND (size($rel_types) = 0 OR type(r) IN $rel_types)
            WITH e, r, s, coalesce(s.name, '') AS sortKey, coalesce(s.id, elementId(s)) AS anchorId
            WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
            RETURN e, r, s, sortKey, anchorId
            ORDER BY sortKey, anchorId
            SKIP $offset LIMIT $limit
            """,
            common_params,
        )
    elif lvl == "system":
        rows = db.run_read(
            """
            MATCH (s:System)-[r1:CONTAINS_PROGRAM|CONTAINS]->(p)
            WHERE any(lbl IN labels(p) WHERE lbl IN ['Program', 'Module', 'Application', 'Table', 'View', 'StoredProcedure', 'Trigger'])
              AND (
                $sys IS NULL
                OR toUpper(coalesce(s.projectName, '')) = $sys
                OR toUpper(coalesce(s.name, '')) = $sys
                OR toUpper(coalesce(p.projectName, '')) = $sys
                OR toUpper(coalesce(p.systemName, '')) = $sys
              )
              AND ($prog IS NULL OR toUpper(coalesce(p.programId, p.name, '')) = $prog)
              AND (size($node_types) = 0 OR coalesce(p.nodeType, labels(p)[0]) IN $node_types)
            WITH s, r1, p, coalesce(s.name, '') + ':' + coalesce(p.name, '') AS sortKey, coalesce(p.id, elementId(p)) AS anchorId
            WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
            OPTIONAL MATCH (p)-[r2:CALLS|READS|WRITES|REFERENCES|IMPORTS|TESTS|HAS_TRIGGER]->(target)
            WHERE any(lbl IN labels(target) WHERE lbl IN ['Program', 'Module', 'File', 'Table', 'View', 'StoredProcedure', 'Trigger', 'Endpoint'])
              AND (size($rel_types) = 0 OR type(r2) IN $rel_types)
              AND (size($node_types) = 0 OR coalesce(target.nodeType, labels(target)[0]) IN $node_types)
            RETURN s, r1, p, r2, target, sortKey, anchorId
            ORDER BY sortKey, anchorId
            SKIP $offset LIMIT $limit
            """,
            common_params,
        )
    elif lvl == "program":
        rows = db.run_read(
            """
            MATCH (p)
            WHERE (p:Program OR p:Module OR p:Table)
              AND ($prog IS NULL OR toUpper(coalesce(p.programId, p.name, '')) = $prog)
              AND (
                $sys IS NULL
                OR toUpper(coalesce(p.projectName, '')) = $sys
                OR toUpper(coalesce(p.systemName, '')) = $sys
                OR toUpper(coalesce(p.system, '')) = $sys
              )
              AND (size($node_types) = 0 OR coalesce(p.nodeType, labels(p)[0]) IN $node_types)
            WITH p, coalesce(p.name, '') AS sortKey, coalesce(p.id, elementId(p)) AS anchorId
            WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
            OPTIONAL MATCH (p)-[r:CALLS|DYNAMIC_CALLS|READS|WRITES|APPLIES|INCLUDES|IMPORTS|TESTS|REFERENCES|HAS_TRIGGER|EXPOSES|DEFINES]->(t)
            WHERE any(lbl IN labels(t) WHERE lbl IN ['Program', 'Module', 'Class', 'Function', 'DynamicCallTarget', 'File', 'Table', 'View', 'StoredProcedure', 'Trigger', 'Endpoint', 'Copybook', 'BusinessRule', 'Rule'])
              AND (size($rel_types) = 0 OR type(r) IN $rel_types)
              AND (size($node_types) = 0 OR coalesce(t.nodeType, labels(t)[0]) IN $node_types)
            RETURN p, r, t, sortKey, anchorId
            ORDER BY sortKey, anchorId
            SKIP $offset LIMIT $limit
            """,
            common_params,
        )
    elif lvl == "section":
        rows = db.run_read(
            """
            MATCH (p)-[r1:DEFINES]->(sec)
            WHERE (p:Program OR p:Module)
              AND any(lbl IN labels(sec) WHERE lbl IN ['Section', 'Class', 'Function'])
              AND ($prog IS NULL OR toUpper(coalesce(p.programId, p.name, '')) = $prog)
              AND (
                $sys IS NULL
                OR toUpper(coalesce(p.projectName, '')) = $sys
                OR toUpper(coalesce(p.systemName, '')) = $sys
                OR toUpper(coalesce(p.system, '')) = $sys
              )
              AND (size($node_types) = 0 OR coalesce(sec.nodeType, labels(sec)[0]) IN $node_types)
            WITH p, r1, sec, coalesce(p.name, '') + ':' + coalesce(sec.name, '') AS sortKey, coalesce(sec.id, elementId(sec)) AS anchorId
            WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
            OPTIONAL MATCH (sec)-[r2:DEFINES|EXPOSES]->(para)
            WHERE any(lbl IN labels(para) WHERE lbl IN ['Paragraph', 'Function', 'Endpoint'])
              AND (size($rel_types) = 0 OR type(r2) IN $rel_types)
              AND (size($node_types) = 0 OR coalesce(para.nodeType, labels(para)[0]) IN $node_types)
            RETURN p, r1, sec, r2, para, sortKey, anchorId
            ORDER BY sortKey, anchorId
            SKIP $offset LIMIT $limit
            """,
            common_params,
        )
    elif lvl == "paragraph":
        rows = db.run_read(
            """
            MATCH (p)-[:DEFINES*1..2]->(para)
            WHERE (p:Program OR p:Module)
              AND any(lbl IN labels(para) WHERE lbl IN ['Paragraph', 'Function'])
              AND ($prog IS NULL OR toUpper(coalesce(p.programId, p.name, '')) = $prog)
              AND (
                $sys IS NULL
                OR toUpper(coalesce(p.projectName, '')) = $sys
                OR toUpper(coalesce(p.systemName, '')) = $sys
                OR toUpper(coalesce(p.system, '')) = $sys
              )
              AND (size($node_types) = 0 OR coalesce(para.nodeType, labels(para)[0]) IN $node_types)
            WITH para, coalesce(para.programId, '') + ':' + coalesce(para.name, '') AS sortKey, coalesce(para.id, elementId(para)) AS anchorId
            WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
            OPTIONAL MATCH (para)-[r:PERFORMS|CALLS|DYNAMIC_CALLS|READS|WRITES|APPLIES|EXPOSES]->(t)
            WHERE (size($rel_types) = 0 OR type(r) IN $rel_types)
              AND (size($node_types) = 0 OR coalesce(t.nodeType, labels(t)[0]) IN $node_types)
            RETURN para, r, t, sortKey, anchorId
            ORDER BY sortKey, anchorId
            SKIP $offset LIMIT $limit
            """,
            common_params,
        )
    else:  # variable
        rows = db.run_read(
            """
            MATCH (p)-[rdef:DEFINES|HAS_COLUMN]->(v)
            WHERE (v:Variable OR v:Column)
              AND ($prog IS NULL OR toUpper(coalesce(p.programId, p.name, '')) = $prog)
              AND (
                $sys IS NULL
                OR toUpper(coalesce(p.projectName, '')) = $sys
                OR toUpper(coalesce(p.systemName, '')) = $sys
                OR toUpper(coalesce(v.projectName, '')) = $sys
                OR toUpper(coalesce(p.system, '')) = $sys
              )
              AND (size($node_types) = 0 OR coalesce(v.nodeType, labels(v)[0]) IN $node_types)
            WITH p, rdef, v, coalesce(v.programId, v.tableName, '') + ':' + coalesce(v.name, '') AS sortKey, coalesce(v.id, elementId(v)) AS anchorId
            WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
            OPTIONAL MATCH (para:Paragraph)-[ru:USES]->(v)
            OPTIONAL MATCH (v)-[rc:CHILD_OF]->(parent:Variable)
            RETURN p, rdef, v, ru, para, rc, parent, sortKey, anchorId
            ORDER BY sortKey, anchorId
            SKIP $offset LIMIT $limit
            """,
            common_params,
        )

    has_more = len(rows) > capped_limit
    page_rows = rows[:capped_limit]
    graph = _collect_subgraph(
        page_rows,
        max_nodes=capped_limit,
        allowed_node_types=nt_filter or None,
        allowed_rel_types=rt_filter or None,
    )
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = _encode_cursor(str(last.get("sortKey") or ""), str(last.get("anchorId") or ""))

    graph["truncated"] = bool(graph["truncated"] or has_more)
    graph["hasMore"] = has_more
    graph["offset"] = safe_offset
    graph["limit"] = capped_limit
    graph["nextOffset"] = safe_offset + capped_limit if has_more else None
    graph["nextCursor"] = next_cursor
    graph["level"] = lvl
    graph["programFilter"] = prog_filter
    graph["systemFilter"] = sys_filter
    graph["nodeTypesFilter"] = nt_filter
    graph["relTypesFilter"] = rt_filter
    return _cache_set(cache_key, graph)


def get_group_clusters(
    db: Neo4jManager,
    settings: Settings,
    group_by: str = "system",
    limit: int = 80,
    offset: int = 0,
    system_id: Optional[str] = None,
    node_types: Optional[List[str]] = None,
    rel_types: Optional[List[str]] = None,
    include_subgraph: bool = True,
) -> Dict[str, Any]:
    """Compute server-side cluster summaries & cross-cluster edges across all Neo4j pages."""
    gb = group_by.strip().lower()
    if gb not in ("system", "program"):
        raise ValueError("group_by must be 'system' or 'program'.")

    capped = max(5, min(limit, settings.graph_max_nodes))
    safe_offset = max(0, offset)
    sys_filter = system_id.strip().upper() if system_id and system_id.strip() else None
    nt_filter, rt_filter = _normalize_filter_types(node_types, rel_types)
    cache_key = ("groups", gb, capped, safe_offset, sys_filter, tuple(nt_filter), tuple(rt_filter), bool(include_subgraph))
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if gb == "system":
        rows = db.run_read(
            """
            MATCH (n)
            WITH coalesce(n.systemName, n.system, CASE WHEN n:System THEN n.name END) AS grpKey, n
            WHERE grpKey IS NOT NULL AND NOT n:Enterprise
              AND ($sys IS NULL OR toUpper(grpKey) = $sys OR toUpper(coalesce(n.projectName, '')) = $sys)
              AND (size($node_types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $node_types)
            WITH toUpper(grpKey) AS grpKey,
                 count(DISTINCT n) AS nodeCount,
                 count(DISTINCT CASE WHEN n:Program OR n:Module THEN n.id END) AS programCount,
                 collect(DISTINCT coalesce(n.nodeType, labels(n)[0]))[0..8] AS sampleTypes
            ORDER BY nodeCount DESC, grpKey
            SKIP $offset LIMIT $limit
            RETURN grpKey, nodeCount, programCount, sampleTypes
            """,
            {"sys": sys_filter, "node_types": nt_filter, "offset": safe_offset, "limit": capped + 1},
        )
    else:
        rows = db.run_read(
            """
            MATCH (n)
            WITH coalesce(n.programId, n.moduleName, CASE WHEN n:Program OR n:Module THEN n.name END) AS grpKey, n
            WHERE grpKey IS NOT NULL
              AND ($sys IS NULL OR toUpper(coalesce(n.projectName, n.systemName, n.system, '')) = $sys)
              AND (size($node_types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $node_types)
            WITH toUpper(grpKey) AS grpKey,
                 max(coalesce(n.systemName, n.system)) AS systemName,
                 count(DISTINCT n) AS nodeCount,
                 count(DISTINCT CASE WHEN n:Paragraph OR n:Section OR n:Function OR n:Class THEN n.id END) AS unitCount,
                 collect(DISTINCT coalesce(n.nodeType, labels(n)[0]))[0..8] AS sampleTypes
            ORDER BY nodeCount DESC, grpKey
            SKIP $offset LIMIT $limit
            RETURN grpKey, systemName, nodeCount, unitCount, sampleTypes
            """,
            {"sys": sys_filter, "node_types": nt_filter, "offset": safe_offset, "limit": capped + 1},
        )

    has_more = len(rows) > capped
    page_rows = rows[:capped]
    keys = [str(r["grpKey"]) for r in page_rows]

    groups = []
    cluster_nodes = []
    for r in page_rows:
        key = str(r["grpKey"])
        gid = f"cluster:{gb}:{key}"
        node_count = int(r.get("nodeCount") or 0)
        prog_count = int(r.get("programCount") or 0) if gb == "system" else 1
        unit_count = int(r.get("unitCount") or 0) if gb == "program" else prog_count
        sys_name = key if gb == "system" else r.get("systemName")
        groups.append(
            {
                "id": gid,
                "key": key,
                "label": f"{key} ({node_count})",
                "groupBy": gb,
                "nodeCount": node_count,
                "programCount": prog_count,
                "unitCount": unit_count,
                "systemName": sys_name,
                "sampleTypes": r.get("sampleTypes") or [],
            }
        )
        if include_subgraph:
            cluster_nodes.append(
                {
                    "id": gid,
                    "label": f"{key} ({node_count})",
                    "nodeType": "System" if gb == "system" else "Program",
                    "properties": {
                        "clusterKey": key,
                        "groupBy": gb,
                        "nodeCount": node_count,
                        "programCount": prog_count,
                        "systemName": sys_name,
                        **({"programId": key} if gb == "program" else {}),
                    },
                }
            )

    cluster_edges = []
    if include_subgraph and keys:
        if gb == "system":
            edge_rows = db.run_read(
                """
                MATCH (a)-[r:CALLS|READS|WRITES|REFERENCES|IMPORTS]->(b)
                WHERE (size($rel_types) = 0 OR type(r) IN $rel_types)
                WITH toUpper(coalesce(a.systemName, a.system, '')) AS srcGrp,
                     toUpper(coalesce(b.systemName, b.system, '')) AS dstGrp,
                     type(r) AS relType,
                     count(r) AS edgeCount
                WHERE srcGrp <> '' AND dstGrp <> '' AND srcGrp <> dstGrp
                  AND srcGrp IN $keys AND dstGrp IN $keys
                RETURN srcGrp, dstGrp, relType, edgeCount
                LIMIT 200
                """,
                {"keys": keys, "rel_types": rt_filter},
            )
        else:
            edge_rows = db.run_read(
                """
                MATCH (a)-[r:CALLS|IMPORTS|REFERENCES]->(b)
                WHERE (a:Program OR a:Module) AND (b:Program OR b:Module)
                  AND (size($rel_types) = 0 OR type(r) IN $rel_types)
                  AND toUpper(a.name) IN $keys AND toUpper(b.name) IN $keys AND toUpper(a.name) <> toUpper(b.name)
                RETURN toUpper(a.name) AS srcGrp, toUpper(b.name) AS dstGrp, type(r) AS relType, count(r) AS edgeCount
                LIMIT 200
                """,
                {"keys": keys, "rel_types": rt_filter},
            )
        for er in edge_rows:
            src_id = f"cluster:{gb}:{er['srcGrp']}"
            dst_id = f"cluster:{gb}:{er['dstGrp']}"
            rtype = str(er["relType"])
            cluster_edges.append(
                {
                    "id": f"{src_id}->{rtype}->{dst_id}",
                    "source": src_id,
                    "target": dst_id,
                    "type": rtype,
                    "properties": {"aggregatedCount": int(er["edgeCount"]), "aggregated": True},
                }
            )

    payload = {
        "groupBy": gb,
        "offset": safe_offset,
        "limit": capped,
        "hasMore": has_more,
        "nextOffset": safe_offset + capped if has_more else None,
        "groups": groups,
        "clusterSubgraph": {
            "nodes": cluster_nodes,
            "edges": cluster_edges,
            "truncated": has_more,
        },
    }
    return _cache_set(cache_key, payload)


def _build_fulltext_query(raw: str, prefix_only: bool = False) -> Optional[str]:
    tokens = re.findall(r"[A-Za-z0-9_]+", raw or "")
    if not tokens:
        return None
    if prefix_only:
        return " AND ".join(f"{tok}*" for tok in tokens[:6])
    return " AND ".join(f"*{tok}*" for tok in tokens[:6])


def search_entities(
    db: Neo4jManager,
    settings: Settings,
    query: str,
    node_types: Optional[List[str]] = None,
    limit: int = 30,
    offset: int = 0,
    system_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    capped = max(1, min(limit, settings.graph_max_nodes))
    safe_offset = max(0, offset)
    valid_types = [t for t in (node_types or []) if t in VALID_NODE_TYPES]
    sys_filter = system_id.strip().upper() if system_id and system_id.strip() else None

    ft_cypher = """
        CALL db.index.fulltext.queryNodes('cognivex_entity_ft', $ftq, {limit: $ft_limit}) YIELD node AS n, score
        WHERE (size($types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $types)
          AND (
            $sys IS NULL
            OR toUpper(coalesce(n.projectName, '')) = $sys
            OR toUpper(coalesce(n.systemName, '')) = $sys
          )
          AND (
            toLower(coalesce(n.name, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.condition, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.sourceFile, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.path, '')) CONTAINS toLower($q)
          )
        RETURN n
        ORDER BY score DESC, coalesce(n.nodeType, labels(n)[0]), n.name
        LIMIT $needed
    """
    needed = safe_offset + capped
    ft_limit = max(120, needed * 4)

    prefix_ft = _build_fulltext_query(q, prefix_only=True)
    wild_ft = _build_fulltext_query(q, prefix_only=False)
    merged_rows: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    for ft_query in (prefix_ft, wild_ft):
        if not ft_query:
            continue
        try:
            ft_rows = db.run_read(
                ft_cypher,
                {
                    "ftq": ft_query,
                    "ft_limit": ft_limit,
                    "q": q,
                    "types": valid_types,
                    "sys": sys_filter,
                    "needed": needed,
                },
            )
            for r in ft_rows:
                ser = _serialize_node(r["n"], include_heavy=False)
                if ser["id"] not in seen_ids:
                    seen_ids.add(ser["id"])
                    merged_rows.append(ser)
                    if len(merged_rows) >= needed:
                        break
            if len(merged_rows) >= needed:
                break
        except Exception:
            pass
    if merged_rows:
        return merged_rows[safe_offset:needed]

    rows = db.run_read(
        """
        MATCH (n)
        WHERE (size($types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $types)
          AND (
            $sys IS NULL
            OR toUpper(coalesce(n.projectName, '')) = $sys
            OR toUpper(coalesce(n.systemName, '')) = $sys
          )
          AND (
            toLower(coalesce(n.name, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.condition, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.sourceFile, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.path, '')) CONTAINS toLower($q)
          )
        RETURN n
        ORDER BY coalesce(n.nodeType, labels(n)[0]), n.name
        SKIP $offset LIMIT $limit
        """,
        {"q": q, "types": valid_types, "sys": sys_filter, "offset": safe_offset, "limit": capped},
    )
    return [_serialize_node(r["n"], include_heavy=False) for r in rows]


def resolve_entity_lookup_id(db: Neo4jManager, node_id: str) -> str:
    """Resolve an exact node id or elementId, falling back only to an unambiguous legacy COBOL id."""
    exact = db.run_read(
        "MATCH (n) WHERE n.id = $node_id OR elementId(n) = $node_id RETURN coalesce(n.id, elementId(n)) AS id LIMIT 1",
        {"node_id": node_id},
    )
    if exact:
        return str(exact[0]["id"])

    parts = node_id.split(":")
    if len(parts) == 2 and parts[0] in ("prog", "file", "copybook"):
        prefix, name = parts[0], parts[1]
        default_cand = f"{prefix}:DEFAULT:{name}"
        candidates = db.run_read(
            """
            MATCH (n)
            WHERE n.id = $default_id
               OR (n.id STARTS WITH $prefix AND n.id ENDS WITH $suffix AND size(split(n.id, ':')) = 3)
            RETURN coalesce(n.id, elementId(n)) AS id
            LIMIT 3
            """,
            {"default_id": default_cand, "prefix": f"{prefix}:", "suffix": f":{name}"},
        )
        if len(candidates) == 1:
            return str(candidates[0]["id"])

    raise KeyError(f"Entity '{node_id}' not found in knowledge graph.")


def expand_node_neighborhood(
    db: Neo4jManager,
    settings: Settings,
    node_id: str,
    limit: int = 50,
    offset: int = 0,
    node_types: Optional[List[str]] = None,
    rel_types: Optional[List[str]] = None,
    cursor: Optional[str] = None,
) -> Dict[str, Any]:
    capped = max(5, min(limit, settings.graph_max_nodes))
    safe_offset = max(0, offset)
    nt_filter, rt_filter = _normalize_filter_types(node_types, rel_types)
    decoded_cursor = _decode_cursor(cursor)
    cursor_key = decoded_cursor[0] if decoded_cursor else None
    cursor_id = decoded_cursor[1] if decoded_cursor else None
    effective_skip = 0 if decoded_cursor else safe_offset

    resolved_id = resolve_entity_lookup_id(db, node_id)
    rows = db.run_read(
        """
        MATCH (n)
        WHERE n.id = $node_id OR elementId(n) = $node_id
        OPTIONAL MATCH (n)-[r]-(nbr)
        WHERE (
          r IS NULL
          OR (
            (size($rel_types) = 0 OR type(r) IN $rel_types)
            AND (size($node_types) = 0 OR coalesce(nbr.nodeType, labels(nbr)[0]) IN $node_types)
          )
        )
        WITH n, r, nbr,
             coalesce(type(r), '') + ':' + coalesce(nbr.name, '') AS sortKey,
             coalesce(nbr.id, elementId(nbr), '') AS anchorId
        WHERE $cursorKey IS NULL OR sortKey > $cursorKey OR (sortKey = $cursorKey AND anchorId > $cursorId)
        RETURN n, r, nbr, sortKey, anchorId
        ORDER BY sortKey, anchorId
        SKIP $offset LIMIT $limit
        """,
        {
            "node_id": resolved_id,
            "node_types": nt_filter,
            "rel_types": rt_filter,
            "cursorKey": cursor_key,
            "cursorId": cursor_id,
            "offset": effective_skip,
            "limit": capped + 1,
        },
    )
    if not rows:
        # Return anchor node cleanly if cursor/filter excluded edges
        anchor = db.run_read(
            "MATCH (n) WHERE n.id = $node_id OR elementId(n) = $node_id RETURN n",
            {"node_id": resolved_id},
        )
        if not anchor:
            raise KeyError(f"Entity '{node_id}' not found in knowledge graph.")
        graph = _collect_subgraph(anchor, max_nodes=capped)
        graph["hasMore"] = False
        graph["offset"] = safe_offset
        graph["nextOffset"] = None
        graph["nextCursor"] = None
        graph["truncated"] = False
        return graph

    has_more = len(rows) > capped
    page_rows = rows[:capped]
    graph = _collect_subgraph(
        page_rows,
        max_nodes=capped,
        allowed_node_types=None,  # always preserve clicked anchor n alongside filtered neighbors
        allowed_rel_types=rt_filter or None,
    )
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = _encode_cursor(str(last.get("sortKey") or ""), str(last.get("anchorId") or ""))

    graph["hasMore"] = has_more
    graph["offset"] = safe_offset
    graph["nextOffset"] = safe_offset + capped if has_more else None
    graph["nextCursor"] = next_cursor
    graph["truncated"] = bool(graph["truncated"] or has_more)
    return graph


def get_connection_overview(db: Neo4jManager, settings: Settings) -> Dict[str, Any]:
    """Return safe, non-secret Neo4j connection & schema metadata."""
    health = db.check_health()
    separate_reader = bool(
        settings.neo4j_read_user
        and settings.neo4j_write_user
        and settings.neo4j_read_user.strip() != settings.neo4j_write_user.strip()
    )
    edition = db.get_edition() if health.get("connected") else "unknown"
    if not health.get("connected"):
        return {
            **health,
            "edition": edition,
            "readAccessMode": "READ_ACCESS",
            "readUser": settings.neo4j_read_user,
            "separateReadUser": separate_reader,
            "labels": [],
            "relationshipTypes": [],
            "constraintsCount": 0,
        }
    stats = get_graph_stats(db)
    constraints = db.run_read("SHOW CONSTRAINTS YIELD name RETURN count(name) AS cnt")
    return {
        **health,
        "edition": edition,
        "readAccessMode": "READ_ACCESS",
        "readUser": settings.neo4j_read_user,
        "separateReadUser": separate_reader,
        "privilegeModel": (
            "enterprise_reader_role+bolt_read_access+cypher_guard"
            if edition == "enterprise"
            else "dedicated_read_user+bolt_read_access+cypher_guard"
        ),
        "labels": [{"label": k, "count": v} for k, v in stats["nodesByType"].items()],
        "relationshipTypes": [{"type": k, "count": v} for k, v in stats["edgesByType"].items()],
        "constraintsCount": constraints[0]["cnt"] if constraints else 0,
    }


def _read_source_snippet(
    source_file: Optional[str],
    start_line: Optional[int],
    end_line: Optional[int],
    stored_snippet: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if stored_snippet:
        base = int(start_line or 1)
        return {
            "file": source_file or "COBOL",
            "lines": [
                {"line": base + idx, "text": txt}
                for idx, txt in enumerate(stored_snippet.splitlines())
            ],
        }
    if not source_file or not start_line:
        return None
    samples_dir = (Path(__file__).resolve().parent.parent.parent.parent / "samples").resolve()
    candidate = (samples_dir / Path(source_file).name).resolve()
    if not str(candidate).startswith(str(samples_dir)) or not candidate.is_file():
        return None
    lines = candidate.read_text(encoding="utf-8", errors="replace").splitlines()
    s_idx = max(1, int(start_line) - 2)
    e_idx = min(len(lines), int(end_line or start_line) + 2)
    if s_idx > len(lines):
        return None
    snippet_lines = [
        {"line": i, "text": lines[i - 1]}
        for i in range(s_idx, e_idx + 1)
    ]
    return {"file": candidate.name, "lines": snippet_lines}


def get_node_details(db: Neo4jManager, node_id: str) -> Dict[str, Any]:
    resolved_id = resolve_entity_lookup_id(db, node_id)
    node_rows = db.run_read(
        "MATCH (n) WHERE n.id = $node_id OR elementId(n) = $node_id RETURN n",
        {"node_id": resolved_id},
    )
    if not node_rows:
        raise KeyError(f"Entity '{node_id}' not found in knowledge graph.")

    node_data = _serialize_node(node_rows[0]["n"], include_heavy=True)
    props = node_data["properties"]

    outgoing_rows = db.run_read(
        """
        MATCH (n)-[r]->(t)
        WHERE n.id = $node_id OR elementId(n) = $node_id
        RETURN type(r) AS relType, properties(r) AS relProps, t
        LIMIT 80
        """,
        {"node_id": resolved_id},
    )
    incoming_rows = db.run_read(
        """
        MATCH (s)-[r]->(n)
        WHERE n.id = $node_id OR elementId(n) = $node_id
        RETURN type(r) AS relType, properties(r) AS relProps, s
        LIMIT 80
        """,
        {"node_id": resolved_id},
    )

    outgoing = [
        {"relType": r["relType"], "relProps": r["relProps"], "node": _serialize_node(r["t"], include_heavy=False)}
        for r in outgoing_rows
    ]
    incoming = [
        {"relType": r["relType"], "relProps": r["relProps"], "node": _serialize_node(r["s"], include_heavy=False)}
        for r in incoming_rows
    ]

    if node_data.get("nodeType") == "Column":
        owning_table = next(
            (item["node"] for item in incoming if item["relType"] == "HAS_COLUMN" and item["node"].get("nodeType") == "Table"),
            None,
        )
        if owning_table:
            tprops = owning_table.get("properties") or {}
            if not props.get("tableName") and owning_table.get("label"):
                props["tableName"] = owning_table["label"]
            if not props.get("schemaName") and tprops.get("schemaName"):
                props["schemaName"] = tprops["schemaName"]
            if not props.get("qualifiedTable"):
                qname = tprops.get("qualifiedName") or (
                    f"{tprops['schemaName']}.{owning_table['label']}"
                    if tprops.get("schemaName") and owning_table.get("label")
                    else owning_table.get("label")
                )
                if qname:
                    props["qualifiedTable"] = qname

    snippet = _read_source_snippet(
        props.get("sourceFile"),
        props.get("startLine"),
        props.get("endLine"),
        props.get("snippet"),
    )

    return {
        "node": node_data,
        "outgoing": outgoing,
        "incoming": incoming,
        "sourceSnippet": snippet,
    }
