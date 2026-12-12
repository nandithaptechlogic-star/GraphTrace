"""Approved, parameterized, bounded read-only Cypher query service for graph exploration."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import Settings
from app.db.neo4j_client import Neo4jManager

ABSTRACTION_LEVELS = ("enterprise", "system", "program", "section", "paragraph", "variable")
VALID_NODE_TYPES = {
    "Enterprise", "System", "Program", "Section", "Paragraph",
    "Function", "Variable", "File", "Table", "BusinessRule", "Rule",
}
VALID_REL_TYPES = {"HAS_SYSTEM", "CONTAINS_PROGRAM", "DEFINES", "CHILD_OF", "CALLS", "PERFORMS", "READS", "WRITES", "USES", "APPLIES"}


def _serialize_node(node: Any) -> Dict[str, Any]:
    props = dict(node)
    labels = list(node.labels) if hasattr(node, "labels") else []
    node_type = props.get("nodeType") or (labels[0] if labels else "Unknown")
    node_id = props.get("id") or getattr(node, "element_id", "")
    return {
        "id": node_id,
        "label": props.get("name") or props.get("programId") or props.get("title") or str(node_id),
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


def _collect_subgraph(rows: List[Dict[str, Any]], max_nodes: int) -> Dict[str, Any]:
    nodes_map: Dict[str, Dict[str, Any]] = {}
    edges_map: Dict[str, Dict[str, Any]] = {}

    for row in rows:
        for val in row.values():
            if val is None:
                continue
            if hasattr(val, "labels"):
                sn = _serialize_node(val)
                if sn["id"] and (sn["id"] in nodes_map or len(nodes_map) < max_nodes):
                    nodes_map[sn["id"]] = sn
            elif hasattr(val, "type") and hasattr(val, "start_node"):
                sr = _serialize_rel(val)
                if sr["source"] and sr["target"]:
                    edges_map[sr["id"]] = sr
            elif isinstance(val, list):
                for item in val:
                    if hasattr(item, "labels"):
                        sn = _serialize_node(item)
                        if sn["id"] and (sn["id"] in nodes_map or len(nodes_map) < max_nodes):
                            nodes_map[sn["id"]] = sn

    # Only keep edges whose endpoints exist in the bounded node set
    bounded_edges = [
        e for e in edges_map.values() if e["source"] in nodes_map and e["target"] in nodes_map
    ]
    return {
        "nodes": list(nodes_map.values()),
        "edges": bounded_edges,
        "truncated": len(nodes_map) >= max_nodes,
    }


def get_graph_stats(db: Neo4jManager) -> Dict[str, Any]:
    node_rows = db.run_read(
        "MATCH (n) RETURN coalesce(n.nodeType, labels(n)[0]) AS nodeType, count(n) AS count ORDER BY count DESC"
    )
    rel_rows = db.run_read(
        "MATCH ()-[r]->() RETURN type(r) AS relType, count(r) AS count ORDER BY count DESC"
    )
    total_nodes = sum(r["count"] for r in node_rows)
    total_edges = sum(r["count"] for r in rel_rows)
    return {
        "totalNodes": total_nodes,
        "totalEdges": total_edges,
        "isEmpty": total_nodes == 0,
        "nodesByType": {r["nodeType"]: r["count"] for r in node_rows},
        "edgesByType": {r["relType"]: r["count"] for r in rel_rows},
    }


def get_overview_subgraph(
    db: Neo4jManager,
    settings: Settings,
    level: str = "system",
    limit: int = 120,
    program_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a clean, level-scoped subgraph so users are never dumped thousands of nodes."""
    lvl = level.lower()
    if lvl not in ABSTRACTION_LEVELS:
        raise ValueError(f"Unsupported abstraction level '{level}'. Expected one of {ABSTRACTION_LEVELS}.")

    capped_limit = max(10, min(limit, settings.graph_max_nodes))
    prog_filter = program_id.strip().upper() if program_id else None

    if lvl == "enterprise":
        rows = db.run_read(
            """
            MATCH (e:Enterprise)-[r:HAS_SYSTEM]->(s:System)
            RETURN e, r, s
            LIMIT $limit
            """,
            {"limit": capped_limit},
        )
    elif lvl == "system":
        rows = db.run_read(
            """
            MATCH (s:System)-[r1:CONTAINS_PROGRAM]->(p:Program)
            OPTIONAL MATCH (p)-[r2:CALLS|READS|WRITES]->(target)
            WHERE target:Program OR target:File OR target:Table
            RETURN s, r1, p, r2, target
            LIMIT $limit
            """,
            {"limit": capped_limit},
        )
    elif lvl == "program":
        rows = db.run_read(
            """
            MATCH (p:Program)
            WHERE $prog IS NULL OR p.programId = $prog OR p.name = $prog
            OPTIONAL MATCH (p)-[r:CALLS|READS|WRITES|APPLIES]->(t)
            WHERE t:Program OR t:File OR t:Table OR t:BusinessRule OR t:Rule
            RETURN p, r, t
            LIMIT $limit
            """,
            {"prog": prog_filter, "limit": capped_limit},
        )
    elif lvl == "section":
        rows = db.run_read(
            """
            MATCH (p:Program)-[r1:DEFINES]->(sec)
            WHERE (sec:Section OR sec:Function) AND ($prog IS NULL OR p.programId = $prog OR p.name = $prog)
            OPTIONAL MATCH (sec)-[r2:DEFINES]->(para:Paragraph)
            RETURN p, r1, sec, r2, para
            LIMIT $limit
            """,
            {"prog": prog_filter, "limit": capped_limit},
        )
    elif lvl == "paragraph":
        rows = db.run_read(
            """
            MATCH (p:Program)-[:DEFINES*1..2]->(para)
            WHERE (para:Paragraph OR para:Function) AND ($prog IS NULL OR p.programId = $prog OR p.name = $prog)
            OPTIONAL MATCH (para)-[r:PERFORMS|CALLS|READS|WRITES|APPLIES]->(t)
            RETURN para, r, t
            LIMIT $limit
            """,
            {"prog": prog_filter, "limit": capped_limit},
        )
    else:  # variable
        rows = db.run_read(
            """
            MATCH (p:Program)-[:DEFINES]->(v:Variable)
            WHERE $prog IS NULL OR p.programId = $prog
            OPTIONAL MATCH (para:Paragraph)-[ru:USES]->(v)
            OPTIONAL MATCH (v)-[rc:CHILD_OF]->(parent:Variable)
            RETURN p, v, ru, para, rc, parent
            LIMIT $limit
            """,
            {"prog": prog_filter, "limit": capped_limit},
        )

    graph = _collect_subgraph(rows, max_nodes=capped_limit)
    graph["level"] = lvl
    graph["programFilter"] = prog_filter
    return graph


def search_entities(
    db: Neo4jManager,
    settings: Settings,
    query: str,
    node_types: Optional[List[str]] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    capped = max(1, min(limit, settings.graph_max_nodes))
    valid_types = [t for t in (node_types or []) if t in VALID_NODE_TYPES]

    rows = db.run_read(
        """
        MATCH (n)
        WHERE (size($types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $types)
          AND (
            toLower(coalesce(n.name, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.condition, '')) CONTAINS toLower($q)
            OR toLower(coalesce(n.sourceFile, '')) CONTAINS toLower($q)
          )
        RETURN n
        ORDER BY coalesce(n.nodeType, labels(n)[0]), n.name
        LIMIT $limit
        """,
        {"q": q, "types": valid_types, "limit": capped},
    )
    return [_serialize_node(r["n"]) for r in rows]


def expand_node_neighborhood(
    db: Neo4jManager,
    settings: Settings,
    node_id: str,
    limit: int = 50,
) -> Dict[str, Any]:
    capped = max(5, min(limit, settings.graph_max_nodes))
    rows = db.run_read(
        """
        MATCH (n)
        WHERE n.id = $node_id OR elementId(n) = $node_id
        OPTIONAL MATCH (n)-[r_out]->(out_n)
        OPTIONAL MATCH (in_n)-[r_in]->(n)
        RETURN n, r_out, out_n, r_in, in_n
        LIMIT $limit
        """,
        {"node_id": node_id, "limit": capped},
    )
    if not rows:
        raise KeyError(f"Entity '{node_id}' not found in knowledge graph.")
    return _collect_subgraph(rows, max_nodes=capped)


def get_connection_overview(db: Neo4jManager, settings: Settings) -> Dict[str, Any]:
    """Return safe, non-secret Neo4j connection & schema metadata."""
    health = db.check_health()
    if not health.get("connected"):
        return {**health, "readAccessMode": "READ_ACCESS", "labels": [], "relationshipTypes": [], "constraintsCount": 0}
    stats = get_graph_stats(db)
    constraints = db.run_read("SHOW CONSTRAINTS YIELD name RETURN count(name) AS cnt")
    return {
        **health,
        "readAccessMode": "READ_ACCESS",
        "readUser": settings.neo4j_read_user,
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
    node_rows = db.run_read(
        "MATCH (n) WHERE n.id = $node_id OR elementId(n) = $node_id RETURN n",
        {"node_id": node_id},
    )
    if not node_rows:
        raise KeyError(f"Entity '{node_id}' not found in knowledge graph.")

    node_data = _serialize_node(node_rows[0]["n"])
    props = node_data["properties"]

    outgoing_rows = db.run_read(
        """
        MATCH (n)-[r]->(t)
        WHERE n.id = $node_id OR elementId(n) = $node_id
        RETURN type(r) AS relType, properties(r) AS relProps, t
        LIMIT 80
        """,
        {"node_id": node_id},
    )
    incoming_rows = db.run_read(
        """
        MATCH (s)-[r]->(n)
        WHERE n.id = $node_id OR elementId(n) = $node_id
        RETURN type(r) AS relType, properties(r) AS relProps, s
        LIMIT 80
        """,
        {"node_id": node_id},
    )

    outgoing = [
        {"relType": r["relType"], "relProps": r["relProps"], "node": _serialize_node(r["t"])}
        for r in outgoing_rows
    ]
    incoming = [
        {"relType": r["relType"], "relProps": r["relProps"], "node": _serialize_node(r["s"])}
        for r in incoming_rows
    ]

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
