"""Upstream and downstream dependency & change-impact traversal over Neo4j."""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Literal, Set, Tuple

from app.config import Settings
from app.db.neo4j_client import Neo4jManager
from app.graph.queries import _serialize_node, resolve_entity_lookup_id

IMPACT_REL_TYPES = [
    "CALLS", "DYNAMIC_CALLS", "PERFORMS", "READS", "WRITES", "USES", "APPLIES",
    "DEFINES", "CHILD_OF", "INCLUDES", "REFERENCES", "HAS_COLUMN", "IMPORTS",
]
ONE_HOP_EDGE_LIMIT = 500

STATIC_DISCLAIMER = (
    "Static dependency analysis reflects structural relationships extracted from ingested source code and database schemas. "
    "It identifies potentially impacted components for engineering review and does not prove a runtime failure will occur."
)


def _fetch_one_hop(
    db: Neo4jManager,
    frontier_ids: List[str],
    direction: Literal["upstream", "downstream"],
) -> Tuple[List[Dict[str, Any]], bool]:
    """Fetch bounded 1-hop neighbors using an approved parameterized read-only Cypher query."""
    if not frontier_ids:
        return [], False
    if direction == "upstream":
        cypher = """
        MATCH (nbr)-[r]->(cur)
        WHERE (cur.id IN $ids OR elementId(cur) IN $ids) AND type(r) IN $rels
        RETURN coalesce(cur.id, elementId(cur)) AS curId, type(r) AS relType, properties(r) AS relProps, nbr AS neighbor
        LIMIT $row_limit
        """
    else:
        cypher = """
        MATCH (cur)-[r]->(nbr)
        WHERE (cur.id IN $ids OR elementId(cur) IN $ids) AND type(r) IN $rels
        RETURN coalesce(cur.id, elementId(cur)) AS curId, type(r) AS relType, properties(r) AS relProps, nbr AS neighbor
        LIMIT $row_limit
        """
    rows = db.run_read(cypher, {"ids": frontier_ids, "rels": IMPACT_REL_TYPES, "row_limit": ONE_HOP_EDGE_LIMIT + 1})
    truncated = len(rows) > ONE_HOP_EDGE_LIMIT
    return rows[:ONE_HOP_EDGE_LIMIT], truncated


def _traverse_direction(
    db: Neo4jManager,
    start_node: Dict[str, Any],
    direction: Literal["upstream", "downstream"],
    max_depth: int,
    max_nodes: int,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], bool, bool]:
    """Bounded BFS preserving multiple paths, cycle detection, and shortest-hop classification."""
    start_id = start_node["id"]
    nodes_by_id: Dict[str, Dict[str, Any]] = {start_id: start_node}
    edges_map: Dict[str, Dict[str, Any]] = {}

    # Track shortest distance and up to 5 distinct paths per impacted node
    best_dist: Dict[str, int] = {}
    paths_by_node: Dict[str, List[Dict[str, Any]]] = {}

    cycle_detected = False
    truncated = False

    # Queue items: (current_node_id, path_node_ids, path_rel_types, path_evidence)
    queue: deque[Tuple[str, List[str], List[str], List[Dict[str, Any]]]] = deque()
    queue.append((start_id, [start_id], [], []))

    # Track (node_id, depth) expansions to prevent combinatorial blowup on dense graphs
    expanded_at: Dict[str, int] = {start_id: 0}

    for depth in range(1, max_depth + 1):
        level_frontier: List[Tuple[str, List[str], List[str], List[Dict[str, Any]]]] = []
        while queue and len(queue[0][2]) == depth - 1:
            level_frontier.append(queue.popleft())

        if not level_frontier:
            break

        frontier_ids = list({item[0] for item in level_frontier})
        rows, hop_truncated = _fetch_one_hop(db, frontier_ids, direction)
        if hop_truncated:
            truncated = True

        adj: Dict[str, List[Dict[str, Any]]] = {}
        for row in rows:
            adj.setdefault(row["curId"], []).append(row)

        for cur_id, path_nodes, path_rels, path_ev in level_frontier:
            for row in adj.get(cur_id, []):
                nbr = _serialize_node(row["neighbor"])
                nbr_id = nbr["id"]
                rel_type = row["relType"]
                rel_props = row["relProps"] or {}

                if nbr_id in path_nodes:
                    cycle_detected = True
                    continue

                if nbr_id not in nodes_by_id and len(nodes_by_id) >= max_nodes:
                    truncated = True
                    continue

                nodes_by_id[nbr_id] = nbr
                src_id = nbr_id if direction == "upstream" else cur_id
                dst_id = cur_id if direction == "upstream" else nbr_id
                edge_id = f"{src_id}->{rel_type}->{dst_id}"
                edges_map[edge_id] = {
                    "id": edge_id,
                    "source": src_id,
                    "target": dst_id,
                    "type": rel_type,
                    "properties": rel_props,
                }

                new_path_nodes = path_nodes + [nbr_id]
                new_path_rels = path_rels + [rel_type]
                new_path_ev = path_ev + [
                    {
                        "relType": rel_type,
                        "sourceFile": rel_props.get("sourceFile"),
                        "startLine": rel_props.get("startLine"),
                        "evidence": rel_props.get("evidence"),
                    }
                ]

                if nbr_id not in best_dist or depth < best_dist[nbr_id]:
                    best_dist[nbr_id] = depth

                node_paths = paths_by_node.setdefault(nbr_id, [])
                if len(node_paths) < 5:
                    node_paths.append(
                        {
                            "nodes": new_path_nodes,
                            "relTypes": new_path_rels,
                            "evidence": new_path_ev,
                        }
                    )

                if depth < max_depth:
                    prev_depth = expanded_at.get(nbr_id)
                    if prev_depth is None or depth <= prev_depth:
                        expanded_at[nbr_id] = depth
                        queue.append((nbr_id, new_path_nodes, new_path_rels, new_path_ev))

    impacted_items: List[Dict[str, Any]] = []
    for nid, dist in sorted(best_dist.items(), key=lambda kv: (kv[1], nodes_by_id[kv[0]]["label"])):
        impacted_items.append(
            {
                "node": nodes_by_id[nid],
                "distance": dist,
                "impactKind": "direct" if dist == 1 else "indirect",
                "direction": direction,
                "paths": paths_by_node.get(nid, []),
            }
        )

    return impacted_items, list(edges_map.values()), cycle_detected, truncated


def analyze_impact(
    db: Neo4jManager,
    settings: Settings,
    node_id: str,
    direction: Literal["upstream", "downstream", "both"] = "both",
    max_depth: int = 4,
) -> Dict[str, Any]:
    resolved_id = resolve_entity_lookup_id(db, node_id)
    rows = db.run_read(
        "MATCH (n) WHERE n.id = $node_id OR elementId(n) = $node_id RETURN n",
        {"node_id": resolved_id},
    )
    if not rows:
        raise KeyError(f"Entity '{node_id}' not found in knowledge graph.")

    target = _serialize_node(rows[0]["n"])
    capped_depth = max(1, min(max_depth, settings.graph_max_depth))
    capped_nodes = settings.graph_max_nodes

    upstream_items: List[Dict[str, Any]] = []
    downstream_items: List[Dict[str, Any]] = []
    all_nodes: Dict[str, Dict[str, Any]] = {target["id"]: target}
    all_edges: Dict[str, Dict[str, Any]] = {}
    cycle_detected = False
    truncated = False

    if direction in ("upstream", "both"):
        up_items, up_edges, up_cycle, up_trunc = _traverse_direction(
            db, target, "upstream", capped_depth, capped_nodes
        )
        upstream_items = up_items
        cycle_detected = cycle_detected or up_cycle
        truncated = truncated or up_trunc
        for item in up_items:
            all_nodes[item["node"]["id"]] = item["node"]
        for e in up_edges:
            all_edges[e["id"]] = e

    if direction in ("downstream", "both"):
        down_items, down_edges, down_cycle, down_trunc = _traverse_direction(
            db, target, "downstream", capped_depth, capped_nodes
        )
        downstream_items = down_items
        cycle_detected = cycle_detected or down_cycle
        truncated = truncated or down_trunc
        for item in down_items:
            all_nodes[item["node"]["id"]] = item["node"]
        for e in down_edges:
            all_edges[e["id"]] = e

    all_impacted = upstream_items + downstream_items
    direct_count = sum(1 for i in all_impacted if i["impactKind"] == "direct")
    indirect_count = sum(1 for i in all_impacted if i["impactKind"] == "indirect")

    return {
        "target": target,
        "direction": direction,
        "maxDepth": capped_depth,
        "cycleDetected": cycle_detected,
        "truncated": truncated,
        "directCount": direct_count,
        "indirectCount": indirect_count,
        "upstream": upstream_items,
        "downstream": downstream_items,
        "subgraph": {
            "nodes": list(all_nodes.values()),
            "edges": list(all_edges.values()),
            "truncated": truncated,
        },
        "disclaimer": STATIC_DISCLAIMER,
    }
