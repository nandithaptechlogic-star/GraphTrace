"""Controlled 9-step natural-language graph exploration pipeline.

This pipeline never allows an LLM to author or execute arbitrary Cypher.
Instead it resolves intent + entities, validates them against an allowlist of
parameterized read-only Cypher templates, retrieves real Neo4j evidence, and
synthesizes explanations strictly grounded in that retrieved evidence.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from app.ai.providers import AIProvider, AIProviderError, build_ai_provider
from app.config import Settings
from app.db.neo4j_client import Neo4jManager
from app.graph.impact import analyze_impact
from app.graph.queries import _collect_subgraph, _serialize_node

APPROVED_TEMPLATES = {
    "PROGRAM_DEPENDENTS_AND_CALLS": "Find upstream callers and downstream dependencies for a Program",
    "PROGRAM_CAPABILITIES_AND_DEPENDENCIES": "Retrieve combined CALL/DYNAMIC_CALL, READ/WRITE file/table, INCLUDE, and APPLIES dependencies",
    "MULTI_HOP_IMPACT_ANALYSIS": "Run bounded upstream/downstream multi-hop dependency and impact analysis",
    "PROGRAM_SUMMARY": "Retrieve Program structure (sections, paragraphs, files, calls, business rules)",
    "FILE_DEPENDENCIES": "Find Programs, Views, Procedures, and Paragraphs that READ or WRITE a File/Table",
    "PROGRAM_FILE_IO": "Find Files/Tables that a specific Program reads or writes",
    "DATABASE_SCHEMA_INFO": "Inspect database Tables, Columns, Foreign Keys, Views, and Stored Procedures",
    "COPYBOOK_USAGE": "Find Copybooks included by COBOL Programs and vice versa",
    "BUSINESS_RULES_LOOKUP": "Find BusinessRules applied by a Program or matching a topic",
    "VARIABLE_USAGE_AND_IMPACT": "Find where a Variable is defined, parent records, and Paragraphs using it",
    "API_ENDPOINTS_AND_FLOWS": "List backend API endpoints, routes, entry points, and frontend callers",
    "LANDSCAPE_OVERVIEW": "Summarize Systems, Programs, Modules, Tables, Views, Procedures, and Files in the enterprise graph",
}

UNSUPPORTED_PATTERNS = (
    r"\b(delete|drop|create|merge|set|remove|detach|alter|insert|update)\b",
    r"\b(weather|stock price|recipe|joke|poem|president)\b",
)


def _detect_intent_and_tokens(question: str) -> Tuple[str, List[str]]:
    q = re.sub(r"'s\b", "", question.strip(), flags=re.IGNORECASE)
    ql = q.lower()

    for pat in UNSUPPORTED_PATTERNS:
        if re.search(pat, ql):
            return "unsupported", []

    # Extract candidate COBOL/code identifiers (including numeric-prefixed paragraphs like 0100)
    raw_tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_.\-]{1,40}", q)
    stop_words = {
        "which", "what", "where", "when", "who", "whom", "whose", "why", "how",
        "does", "do", "did", "are", "is", "was", "were", "be", "been", "being",
        "the", "this", "that", "these", "those", "there", "here", "any", "some",
        "me", "my", "you", "your", "we", "our", "it", "its", "they", "them",
        "can", "could", "would", "should", "will", "may", "might", "must",
        "program", "programs", "module", "modules", "cobol", "rule", "rules",
        "business", "variable", "variables", "field", "fields", "file", "files",
        "table", "tables", "database", "schema", "schemas", "depend", "depends",
        "dependent", "dependency", "dependencies", "affect", "affected", "impact",
        "impacted", "change", "changes", "changed", "modify", "modified", "modifying",
        "read", "reads", "write", "writes", "call", "calls", "used", "uses", "use",
        "explain", "summarize", "summary", "tell", "show", "give", "find", "list",
        "describe", "about", "from", "into", "with", "relate", "related", "apply",
        "applied", "applies", "happens", "happen", "and", "or", "not", "in", "on",
        "to", "of", "for", "if", "all", "system", "systems", "enterprise", "graph", "please",
        "main", "repository", "repo", "codebase", "project", "application",
        "applications", "structure", "architecture", "component", "components",
        "indirect", "indirectly", "direct", "directly", "relationship",
        "relationships", "responsibility", "responsibilities", "purpose",
        "overview", "landscape", "copybook", "copybooks", "break", "breaks",
        "module", "modules", "exist", "exists", "existing", "present",
        "available", "list", "contain", "contains", "consist", "consists",
        "have", "has", "had", "function", "functions", "class", "classes",
        "route", "routes", "endpoint", "endpoints", "api", "apis",
        "backend", "frontend", "defined", "define", "particular", "selected",
        "important", "entry", "point", "points", "each", "declared",
        "referenced", "trigger", "triggers", "foreign-key", "foreign-keys",
        "primary-key", "primary-keys", "auto-increment",
    }
    candidates: List[str] = []
    for raw in raw_tokens:
        cleaned_tok = raw.strip(".,?!'\"")
        low = cleaned_tok.lower()
        if not cleaned_tok or low in stop_words:
            continue
        if len(cleaned_tok) < 3 and not cleaned_tok.isdigit():
            continue
        candidates.append(cleaned_tok.upper())

    has_copybook = bool(re.search(r"\b(copybook|copybooks|include|includes)\b", ql)) or ".cpy" in ql
    has_api_endpoints = bool(re.search(r"\b(route|routes|endpoint|endpoints|api|apis|entry point|entry points)\b", ql))
    has_schema = bool(
        re.search(
            r"\b(foreign[- ]key|primary[- ]key|column|columns|stored procedure|stored procedures|procedure|procedures|view|views|trigger|triggers|schema|schemas|ddl|reference|references|referenced)\b",
            ql,
        )
    )
    has_rules = bool(
        re.search(r"\b(rule|rules|eligibility|interest|discount|overdraft|condition)\b", ql)
    )
    has_file_io_verb = bool(re.search(r"\b(file|files|dataset|read|reads|write|writes)\b", ql)) or ".dat" in ql or ".rpt" in ql
    has_table_mention = bool(re.search(r"\b(table|tables|database)\b", ql))
    has_calls = bool(re.search(r"\b(depend|depends|dependent|dependencies|call|calls|caller|callers|upstream|downstream|callee|import|imports)\b", ql))
    has_impact = bool(
        re.search(r"\b(indirect|indirectly|impact|impacted|affect|affected|what happens|change|changes|modified|break)\b", ql)
    )
    has_vars = bool(
        re.search(r"\b(variable|variables|field|fields|data item|used|relationship|relationships)\b", ql)
    ) or "pic " in ql or any("-" in c for c in candidates)

    if not candidates:
        if has_api_endpoints:
            return "api_endpoints", []
        if has_schema or has_table_mention:
            return "database_schema", []
        if re.search(
            r"\b(application|applications|system|systems|enterprise|landscape|repository|repo|codebase|structure|architecture|overview|main|module|modules)\b",
            ql,
        ):
            return "landscape_overview", []

    if has_impact:
        return "multi_hop_impact", candidates

    # Multi-facet questions (e.g. "What does BATCHSET call and read?") route to combined template
    facet_count = sum(1 for flag in (has_calls, has_file_io_verb, has_rules, has_copybook) if flag)
    if facet_count >= 2 and candidates:
        return "program_combined", candidates

    if has_copybook:
        return "copybook_usage", candidates
    if has_api_endpoints:
        return "api_endpoints", candidates
    if has_schema or (has_table_mention and not candidates):
        return "database_schema", candidates
    if has_rules:
        return "business_rules", candidates
    if has_file_io_verb or has_table_mention:
        return "file_dependencies", candidates
    if has_calls:
        return "program_dependencies", candidates
    if has_vars:
        return "variable_usage", candidates
    if any(w in ql for w in ("explain", "purpose", "what does", "summarize", "overview", "describe", "responsibilities", "architecture")):
        if not candidates:
            return "landscape_overview", []
        return "program_summary", candidates
    if candidates:
        return "program_summary", candidates
    return "unsupported", []


def _resolve_entities(
    db: Neo4jManager,
    tokens: List[str],
    preferred_types: Optional[List[str]] = None,
    project: Optional[str] = None,
) -> List[Dict[str, Any]]:
    if not tokens:
        return []
    found: Dict[str, Dict[str, Any]] = {}
    for tok in tokens[:5]:
        rows = db.run_read(
            """
            MATCH (n)
            WHERE ($types IS NULL OR size($types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $types)
              AND (
                $proj IS NULL
                OR toUpper(coalesce(n.projectName, '')) = $proj
                OR toUpper(coalesce(n.systemName, '')) = $proj
              )
              AND (
                toUpper(coalesce(n.name, '')) = $tok
                OR toUpper(coalesce(n.qualifiedName, '')) = $tok
                OR toUpper(coalesce(n.programId, '')) = $tok
                OR toUpper(coalesce(n.shortName, '')) = $tok
                OR toUpper(coalesce(n.name, '')) CONTAINS $tok
                OR toUpper(coalesce(n.qualifiedName, '')) CONTAINS $tok
                OR toUpper(coalesce(n.sourceFile, '')) CONTAINS $tok
                OR toUpper(coalesce(n.path, '')) CONTAINS $tok
                OR toUpper(coalesce(n.condition, '')) CONTAINS $tok
              )
            RETURN n
            ORDER BY CASE WHEN toUpper(coalesce(n.qualifiedName, '')) = $tok OR toUpper(coalesce(n.name, '')) = $tok OR toUpper(coalesce(n.shortName, '')) = $tok THEN 0 ELSE 1 END,
                     coalesce(n.nodeType, labels(n)[0]), n.name
            LIMIT 12
            """,
            {"tok": tok, "types": preferred_types or [], "proj": project},
        )
        for r in rows:
            sn = _serialize_node(r["n"])
            found[sn["id"]] = sn
    return list(found.values())


def _execute_approved_template(
    db: Neo4jManager,
    settings: Settings,
    intent: str,
    entities: List[Dict[str, Any]],
    tokens: List[str],
    project: Optional[str] = None,
) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
    """Select and run an approved parameterized Cypher template. Returns (template_name, subgraph, evidence_rows)."""
    max_nodes = min(80, settings.graph_max_nodes)

    if intent == "api_endpoints":
        template = "API_ENDPOINTS_AND_FLOWS"
        rows = db.run_read(
            """
            MATCH (src)-[r:EXPOSES|CALLS]->(ep:Endpoint)
            WHERE ($proj IS NULL OR toUpper(coalesce(ep.projectName, ep.systemName, '')) = $proj)
            OPTIONAL MATCH (mod:Module)-[:DEFINES]->(src)
            RETURN src, r, ep, mod
            LIMIT 80
            """,
            {"proj": project},
        )
        ev = [
            {
                "endpoint": r["ep"].get("name"),
                "method": r["ep"].get("method"),
                "path": r["ep"].get("path"),
                "relation": r["r"].type,
                "component": (r["mod"].get("name") if r.get("mod") else None) or r["src"].get("name"),
                "componentType": r["src"].get("nodeType"),
                "sourceFile": r["r"].get("sourceFile") or r["ep"].get("sourceFile"),
                "startLine": r["r"].get("startLine") or r["ep"].get("startLine") or 1,
            }
            for r in rows
        ]
        if not ev:
            # Fallback to Module entry points if no HTTP endpoints exist (e.g. CLI/Rust entry points)
            entry_rows = db.run_read(
                """
                MATCH (m:Module)
                WHERE m.isEntryPoint = true
                  AND ($proj IS NULL OR toUpper(coalesce(m.projectName, m.systemName, '')) = $proj)
                OPTIONAL MATCH (m)-[r:IMPORTS|DEFINES]->(t)
                RETURN m, r, t
                LIMIT 60
                """,
                {"proj": project},
            )
            ev = [
                {
                    "endpoint": r["m"].get("name"),
                    "method": "ENTRY",
                    "path": r["m"].get("sourceFile"),
                    "relation": r["r"].type if r.get("r") else "ENTRY_POINT",
                    "component": r["t"].get("name") if r.get("t") else r["m"].get("name"),
                    "componentType": r["m"].get("language") or "Module",
                    "sourceFile": r["m"].get("sourceFile"),
                    "startLine": r["m"].get("startLine") or 1,
                }
                for r in entry_rows
            ]
            return template, _collect_subgraph(entry_rows, max_nodes), ev
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "copybook_usage":
        template = "COPYBOOK_USAGE"
        cb_ids = [e["id"] for e in entities if e["nodeType"] == "Copybook"]
        prog_ids = [e["id"] for e in entities if e["nodeType"] == "Program"]
        rows = db.run_read(
            """
            MATCH (p:Program)-[r:INCLUDES]->(c:Copybook)
            WHERE (
                $proj IS NULL
                OR toUpper(coalesce(p.projectName, '')) = $proj
                OR toUpper(coalesce(p.systemName, '')) = $proj
              )
              AND (
                (size($cbIds) > 0 AND c.id IN $cbIds)
                OR (size($progIds) > 0 AND p.id IN $progIds)
                OR (size($cbIds) = 0 AND size($progIds) = 0)
              )
            RETURN p, r, c
            LIMIT 60
            """,
            {"cbIds": cb_ids[:5], "progIds": prog_ids[:5], "proj": project},
        )
        ev = [
            {
                "programId": r["p"].get("programId") or r["p"].get("name"),
                "copybook": r["c"].get("name"),
                "sourceFile": r["r"].get("sourceFile") or r["p"].get("sourceFile"),
                "startLine": r["r"].get("startLine"),
            }
            for r in rows
        ]
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "database_schema":
        template = "DATABASE_SCHEMA_INFO"
        target_ids = [e["id"] for e in entities if e["nodeType"] in ("Table", "View", "StoredProcedure", "Trigger", "Program", "Module", "Function")]
        rows = db.run_read(
            """
            MATCH (t:Table)
            WHERE (size($ids) = 0 OR coalesce(t.id, elementId(t)) IN $ids)
              AND ($proj IS NULL OR toUpper(coalesce(t.projectName, t.systemName, '')) = $proj)
            OPTIONAL MATCH (t)-[fkOut:REFERENCES]->(refTbl:Table)
            OPTIONAL MATCH (srcTbl:Table)-[fkIn:REFERENCES]->(t)
            OPTIONAL MATCH (t)-[ht:HAS_TRIGGER]->(trig:Trigger)
            OPTIONAL MATCH (acc)-[accRel:READS|WRITES]->(t)
            OPTIONAL MATCH (t)-[hc:HAS_COLUMN]->(col:Column)
            RETURN t, hc, col, fkOut, refTbl, fkIn, srcTbl, ht, trig, accRel, acc
            LIMIT 200
            """,
            {"ids": target_ids[:5], "proj": project},
        )
        ev_rels = []
        ev_cols = []
        seen_ev = set()
        for r in rows:
            t_node = r["t"]
            t_name = t_node.get("qualifiedName") or t_node.get("name")
            if r.get("fkOut") and r.get("refTbl"):
                ref_name = r["refTbl"].get("qualifiedName") or r["refTbl"].get("name")
                key = ("fkOut", t_name, ref_name)
                if key not in seen_ev:
                    seen_ev.add(key)
                    ev_rels.append(
                        {
                            "table": t_name,
                            "relation": "REFERENCES",
                            "relatedTable": ref_name,
                            "constraint": r["fkOut"].get("constraintName"),
                            "sourceFile": r["fkOut"].get("sourceFile") or t_node.get("sourceFile"),
                            "startLine": r["fkOut"].get("startLine") or t_node.get("startLine") or 1,
                        }
                    )
            if r.get("fkIn") and r.get("srcTbl"):
                src_name = r["srcTbl"].get("qualifiedName") or r["srcTbl"].get("name")
                key = ("fkIn", src_name, t_name)
                if key not in seen_ev:
                    seen_ev.add(key)
                    ev_rels.append(
                        {
                            "table": src_name,
                            "relation": "REFERENCES",
                            "relatedTable": t_name,
                            "constraint": r["fkIn"].get("constraintName"),
                            "sourceFile": r["fkIn"].get("sourceFile") or r["srcTbl"].get("sourceFile"),
                            "startLine": r["fkIn"].get("startLine") or r["srcTbl"].get("startLine") or 1,
                        }
                    )
            if r.get("trig") and r.get("ht"):
                tr_name = r["trig"].get("name")
                key = ("trig", t_name, tr_name)
                if key not in seen_ev:
                    seen_ev.add(key)
                    ev_rels.append(
                        {
                            "accessor": tr_name,
                            "accessorType": "Trigger",
                            "operation": f"{r['ht'].get('timing', '')} {r['ht'].get('event', '')}".strip() or "TRIGGER",
                            "table": t_name,
                            "origin": r["ht"].get("relationshipOrigin"),
                            "sourceFile": r["trig"].get("sourceFile"),
                            "startLine": r["trig"].get("startLine") or 1,
                        }
                    )
            if r.get("acc") and r.get("accRel"):
                key = ("acc", r["acc"].get("name"), r["accRel"].type, t_name)
                if key not in seen_ev:
                    seen_ev.add(key)
                    ev_rels.append(
                        {
                            "accessor": r["acc"].get("name"),
                            "accessorType": r["acc"].get("nodeType") or "Entity",
                            "operation": r["accRel"].type,
                            "table": t_name,
                            "origin": r["accRel"].get("relationshipOrigin"),
                            "sourceFile": r["accRel"].get("sourceFile") or t_node.get("sourceFile"),
                            "startLine": r["accRel"].get("startLine") or 1,
                        }
                    )
            if r.get("col"):
                col_name = r["col"].get("name")
                key = ("col", t_name, col_name)
                if key not in seen_ev and len(ev_cols) < 40:
                    seen_ev.add(key)
                    ev_cols.append(
                        {
                            "table": t_name,
                            "column": col_name,
                            "dataType": r["col"].get("dataType"),
                            "isPrimaryKey": r["col"].get("isPrimaryKey"),
                            "sourceFile": t_node.get("sourceFile"),
                            "startLine": t_node.get("startLine") or 1,
                        }
                    )
        ev = ev_rels + ev_cols
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "landscape_overview":
        template = "LANDSCAPE_OVERVIEW"
        rows = db.run_read(
            """
            MATCH (s:System)-[r1:CONTAINS_PROGRAM|CONTAINS]->(p)
            WHERE (p:Program OR p:Module OR p:Table OR p:View OR p:StoredProcedure OR p:Trigger)
              AND (
                $proj IS NULL
                OR toUpper(coalesce(s.projectName, '')) = $proj
                OR toUpper(coalesce(s.name, '')) = $proj
                OR toUpper(coalesce(p.projectName, '')) = $proj
                OR toUpper(coalesce(p.systemName, '')) = $proj
              )
            OPTIONAL MATCH (p)-[r2:CALLS|DYNAMIC_CALLS|READS|WRITES|REFERENCES|INCLUDES|IMPORTS|TESTS|HAS_TRIGGER]->(t)
            RETURN s, r1, p, r2, t
            LIMIT 80
            """,
            {"proj": project},
        )
        ev = [
            {
                "system": r["s"].get("name"),
                "programId": r["p"].get("programId") or r["p"].get("qualifiedName") or r["p"].get("name"),
                "entityType": r["p"].get("nodeType"),
                "sourceFile": r["p"].get("sourceFile"),
                "startLine": r["p"].get("startLine") or 1,
                "rel": r["r2"].type if r.get("r2") else None,
                "target": (r["t"].get("qualifiedName") or r["t"].get("name")) if r.get("t") else None,
                "relSourceFile": r["r2"].get("sourceFile") if r.get("r2") else None,
                "relStartLine": r["r2"].get("startLine") if r.get("r2") else None,
            }
            for r in rows
        ]
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "program_combined":
        template = "PROGRAM_CAPABILITIES_AND_DEPENDENCIES"
        target_ids = [e["id"] for e in entities if e["nodeType"] in ("Program", "File", "Table", "Variable")]
        if not target_ids:
            return template, {"nodes": [], "edges": []}, []
        rows = db.run_read(
            """
            MATCH (p) WHERE p.id IN $ids
            OPTIONAL MATCH (caller)-[ru:CALLS|DYNAMIC_CALLS|READS|WRITES|USES]->(p)
            OPTIONAL MATCH (p)-[rd:CALLS|DYNAMIC_CALLS|READS|WRITES|APPLIES|INCLUDES]->(t)
            RETURN p, ru, caller, rd, t
            LIMIT 80
            """,
            {"ids": target_ids[:3]},
        )
        ev: List[Dict[str, Any]] = []
        seen_keys = set()
        for r in rows:
            p_node = r["p"]
            pname = p_node.get("programId") or p_node.get("name")
            if r.get("rd") and r.get("t"):
                t_node = r["t"]
                t_name = t_node.get("qualifiedName") or t_node.get("name")
                key = ("out", pname, r["rd"].type, t_name)
                if key not in seen_keys:
                    seen_keys.add(key)
                    ev.append(
                        {
                            "programId": pname,
                            "direction": "outgoing",
                            "relType": r["rd"].type,
                            "targetType": t_node.get("nodeType"),
                            "targetName": t_name,
                            "viaParagraph": r["rd"].get("viaParagraph"),
                            "sourceFile": r["rd"].get("sourceFile") or p_node.get("sourceFile"),
                            "startLine": r["rd"].get("startLine"),
                            "evidence": r["rd"].get("evidence"),
                        }
                    )
            if r.get("ru") and r.get("caller"):
                c_node = r["caller"]
                cname = c_node.get("programId") or c_node.get("name")
                key = ("in", cname, r["ru"].type, pname)
                if key not in seen_keys:
                    seen_keys.add(key)
                    ev.append(
                        {
                            "programId": pname,
                            "direction": "incoming",
                            "relType": r["ru"].type,
                            "upstreamEntity": cname,
                            "upstreamType": c_node.get("nodeType"),
                            "upSourceFile": r["ru"].get("sourceFile") or c_node.get("sourceFile"),
                            "upLine": r["ru"].get("startLine"),
                            "evidence": r["ru"].get("evidence"),
                        }
                    )
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "program_dependencies":
        template = "PROGRAM_DEPENDENTS_AND_CALLS"
        target_ids = [
            e["id"]
            for e in entities
            if e["nodeType"] in ("Program", "Module", "Class", "Function", "Endpoint", "File", "Table", "Variable")
        ]
        if not target_ids:
            return template, {"nodes": [], "edges": []}, []
        ev_rows = db.run_read(
            """
            MATCH (target) WHERE target.id IN $ids
            OPTIONAL MATCH (caller)-[ru:CALLS|READS|WRITES|USES|IMPORTS|TESTS|EXPOSES|REFERENCES]->(target)
            OPTIONAL MATCH (target)-[rd:CALLS|READS|WRITES|APPLIES|IMPORTS|TESTS|EXPOSES|REFERENCES]->(callee)
            RETURN target.name AS targetName,
                   target.nodeType AS targetType,
                   caller.name AS upstreamEntity,
                   caller.nodeType AS upstreamType,
                   type(ru) AS upstreamRel,
                   ru.sourceFile AS upSourceFile,
                   ru.startLine AS upLine,
                   callee.name AS downstreamEntity,
                   callee.nodeType AS downstreamType,
                   type(rd) AS downstreamRel,
                   rd.sourceFile AS downSourceFile,
                   rd.startLine AS downLine
            LIMIT 60
            """,
            {"ids": target_ids[:3]},
        )
        vis_rows = db.run_read(
            """
            MATCH (target) WHERE target.id IN $ids
            OPTIONAL MATCH (caller)-[ru:CALLS|READS|WRITES|USES|IMPORTS|TESTS|EXPOSES|REFERENCES]->(target)
            OPTIONAL MATCH (target)-[rd:CALLS|READS|WRITES|APPLIES|IMPORTS|TESTS|EXPOSES|REFERENCES]->(callee)
            RETURN target, ru, caller, rd, callee
            LIMIT 80
            """,
            {"ids": target_ids[:3]},
        )
        return template, _collect_subgraph(vis_rows, max_nodes), ev_rows

    if intent == "multi_hop_impact":
        template = "MULTI_HOP_IMPACT_ANALYSIS"
        if not entities:
            return template, {"nodes": [], "edges": []}, []
        target = entities[0]
        impact_res = analyze_impact(db, settings, node_id=target["id"], direction="both", max_depth=4)
        ev = []
        for item in impact_res["upstream"][:15]:
            first_path = item["paths"][0]["evidence"][0] if item["paths"] and item["paths"][0]["evidence"] else {}
            ev.append(
                {
                    "direction": "upstream",
                    "impactKind": item["impactKind"],
                    "distance": item["distance"],
                    "entity": item["node"]["label"],
                    "nodeType": item["node"]["nodeType"],
                    "sourceFile": first_path.get("sourceFile") or item["node"]["properties"].get("sourceFile"),
                    "startLine": first_path.get("startLine") or item["node"]["properties"].get("startLine"),
                }
            )
        for item in impact_res["downstream"][:15]:
            first_path = item["paths"][0]["evidence"][0] if item["paths"] and item["paths"][0]["evidence"] else {}
            ev.append(
                {
                    "direction": "downstream",
                    "impactKind": item["impactKind"],
                    "distance": item["distance"],
                    "entity": item["node"]["label"],
                    "nodeType": item["node"]["nodeType"],
                    "sourceFile": first_path.get("sourceFile") or item["node"]["properties"].get("sourceFile"),
                    "startLine": first_path.get("startLine") or item["node"]["properties"].get("startLine"),
                }
            )
        return template, impact_res["subgraph"], ev

    if intent == "file_dependencies":
        file_ids = [e["id"] for e in entities if e["nodeType"] in ("File", "Table")]
        if file_ids:
            template = "FILE_DEPENDENCIES"
            rows = db.run_read(
                """
                MATCH (p)-[r:READS|WRITES]->(f)
                WHERE coalesce(f.id, elementId(f)) IN $ids AND (f:File OR f:Table) AND (p:Program OR p:Paragraph OR p:View OR p:StoredProcedure)
                RETURN p, r, f
                LIMIT 60
                """,
                {"ids": file_ids[:5]},
            )
            ev = [
                {
                    "entity": r["p"].get("name"),
                    "entityType": r["p"].get("nodeType"),
                    "programId": r["p"].get("programId"),
                    "operation": r["r"].type,
                    "file": r["f"].get("qualifiedName") or r["f"].get("name"),
                    "sourceFile": r["r"].get("sourceFile"),
                    "startLine": r["r"].get("startLine"),
                    "evidence": r["r"].get("evidence"),
                }
                for r in rows
            ]
            return template, _collect_subgraph(rows, max_nodes), ev

        # Handle "Which files does ACCTMGR read and write?"
        prog_ids = [e["id"] for e in entities if e["nodeType"] == "Program"]
        if not prog_ids:
            return "FILE_DEPENDENCIES", {"nodes": [], "edges": []}, []
        template = "PROGRAM_FILE_IO"
        rows = db.run_read(
            """
            MATCH (p:Program)-[r:READS|WRITES]->(f)
            WHERE coalesce(p.id, elementId(p)) IN $ids AND (f:File OR f:Table)
            RETURN p, r, f
            LIMIT 60
            """,
            {"ids": prog_ids[:3]},
        )
        ev = [
            {
                "entity": r["p"].get("name"),
                "entityType": "Program",
                "programId": r["p"].get("programId") or r["p"].get("name"),
                "operation": r["r"].type,
                "file": r["f"].get("qualifiedName") or r["f"].get("name"),
                "sourceFile": r["r"].get("sourceFile"),
                "startLine": r["r"].get("startLine"),
                "evidence": r["r"].get("evidence"),
            }
            for r in rows
        ]
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "business_rules":
        template = "BUSINESS_RULES_LOOKUP"
        prog_names = [e["properties"].get("programId") or e["label"] for e in entities if e["nodeType"] == "Program"]
        rule_ids = [e["id"] for e in entities if e["nodeType"] in ("BusinessRule", "Rule")]
        expanded_tokens = list(dict.fromkeys(tokens + (["RATE", "APR", "DISCOUNT"] if "INTEREST" in tokens else [])))
        rows = db.run_read(
            """
            MATCH (p:Program)-[:APPLIES]->(br)
            WHERE (br:BusinessRule OR br:Rule)
              AND (
                $proj IS NULL
                OR toUpper(coalesce(p.projectName, '')) = $proj
                OR toUpper(coalesce(p.systemName, '')) = $proj
              )
            OPTIONAL MATCH (para:Paragraph)-[:APPLIES]->(br)
            OPTIONAL MATCH (para)-[:USES]->(v:Variable)
            WITH p, br, collect(DISTINCT toUpper(coalesce(v.name, ''))) AS usedVars
            WHERE (size($progs) > 0 AND p.programId IN $progs)
               OR (size($rids) > 0 AND coalesce(br.id, elementId(br)) IN $rids)
               OR (
                   size($progs) = 0 AND size($rids) = 0 AND size($tokens) > 0 AND (
                       any(t IN $tokens WHERE toUpper(coalesce(br.condition, br.name, '')) CONTAINS t)
                       OR any(t IN $tokens WHERE toUpper(coalesce(p.sourceFile, '')) CONTAINS t)
                       OR any(t IN $tokens WHERE any(vn IN usedVars WHERE vn CONTAINS t))
                   )
               )
            RETURN DISTINCT p, br
            LIMIT 50
            """,
            {"progs": prog_names, "rids": rule_ids, "tokens": expanded_tokens, "proj": project},
        )
        ev = [
            {
                "programId": r["p"].get("programId") or r["p"].get("name"),
                "ruleId": r["br"].get("id"),
                "kind": r["br"].get("kind"),
                "condition": r["br"].get("condition") or r["br"].get("name"),
                "paragraph": r["br"].get("paragraphName"),
                "sourceFile": r["br"].get("sourceFile"),
                "startLine": r["br"].get("startLine"),
                "endLine": r["br"].get("endLine"),
            }
            for r in rows
        ]
        # Build clean subgraph nodes/edges for visualization
        vis_rows = db.run_read(
            """
            MATCH (p:Program)-[r:APPLIES]->(br)
            WHERE coalesce(br.id, elementId(br)) IN $found_ids
            RETURN p, r, br
            LIMIT 50
            """,
            {"found_ids": [r["br"].get("id") or r["br"].element_id for r in rows]},
        ) if rows else []
        return template, _collect_subgraph(vis_rows, max_nodes), ev

    if intent == "variable_usage":
        template = "VARIABLE_USAGE_AND_IMPACT"
        var_ids = [e["id"] for e in entities if e["nodeType"] == "Variable"]
        if not var_ids:
            return template, {"nodes": [], "edges": []}, []
        rows = db.run_read(
            """
            MATCH (v:Variable) WHERE v.id IN $ids
            OPTIONAL MATCH (para:Paragraph)-[ru:USES]->(v)
            OPTIONAL MATCH (prog:Program)-[rd:DEFINES]->(v)
            OPTIONAL MATCH (v)-[rc:CHILD_OF]->(parent:Variable)
            RETURN v, ru, para, rd, prog, rc, parent
            LIMIT 80
            """,
            {"ids": var_ids[:5]},
        )
        ev = [
            {
                "variable": r["v"].get("name"),
                "programId": r["v"].get("programId"),
                "level": r["v"].get("level"),
                "picture": r["v"].get("picture"),
                "storageSection": r["v"].get("storageSection"),
                "usedByParagraph": r["para"].get("name") if r.get("para") else None,
                "parentRecord": r["parent"].get("name") if r.get("parent") else r["v"].get("parentName"),
                "sourceFile": r["ru"].get("sourceFile") if r.get("ru") else r["v"].get("sourceFile"),
                "usageLine": r["ru"].get("startLine") if r.get("ru") else r["v"].get("startLine"),
            }
            for r in rows
        ]
        return template, _collect_subgraph(rows, max_nodes), ev

    # Default: PROGRAM_SUMMARY
    template = "PROGRAM_SUMMARY"
    prog_ids = [e["id"] for e in entities if e["nodeType"] in ("Program", "Module", "Class", "Function")]
    if not prog_ids:
        return template, {"nodes": [], "edges": []}, []
    rows = db.run_read(
        """
        MATCH (p) WHERE p.id IN $ids
        OPTIONAL MATCH (p)-[r:DEFINES|CALLS|READS|WRITES|APPLIES|IMPORTS|EXPOSES|TESTS]->(t)
        WHERE NOT t:Variable
        RETURN p, r, t
        LIMIT 80
        """,
        {"ids": prog_ids[:2]},
    )
    ev = [
        {
            "programId": r["p"].get("programId"),
            "sourceFile": r["p"].get("sourceFile"),
            "validationStatus": r["p"].get("validationStatus"),
            "relType": r["r"].type if r.get("r") else None,
            "targetType": r["t"].get("nodeType") if r.get("t") else None,
            "targetName": r["t"].get("name") if r.get("t") else None,
            "targetFile": r["t"].get("sourceFile") if r.get("t") else None,
            "startLine": r["r"].get("startLine") if r.get("r") else None,
        }
        for r in rows
    ]
    return template, _collect_subgraph(rows, max_nodes), ev


def _build_citations(evidence_rows: List[Dict[str, Any]], entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    citations: List[Dict[str, Any]] = []
    for e in entities:
        p = e.get("properties", {})
        key = (e["label"], e["nodeType"], p.get("sourceFile"), p.get("startLine"))
        if key not in seen:
            seen.add(key)
            citations.append(
                {
                    "entity": e["label"],
                    "nodeType": e["nodeType"],
                    "sourceFile": p.get("sourceFile"),
                    "startLine": p.get("startLine"),
                    "endLine": p.get("endLine"),
                }
            )
    for row in evidence_rows:
        src = (
            row.get("sourceFile")
            or row.get("relSourceFile")
            or row.get("upSourceFile")
            or row.get("downSourceFile")
            or row.get("targetFile")
        )
        line = (
            row.get("startLine")
            or row.get("relStartLine")
            or row.get("upLine")
            or row.get("downLine")
            or row.get("usageLine")
        )
        name = (
            row.get("programId")
            or row.get("program")
            or row.get("upstreamEntity")
            or row.get("targetName")
            or row.get("variable")
            or row.get("file")
            or row.get("table")
            or row.get("copybook")
            or row.get("component")
            or row.get("endpoint")
        )
        if name and (src or line):
            key = (str(name), "Evidence", src, line)
            if key not in seen:
                seen.add(key)
                citations.append(
                    {
                        "entity": str(name),
                        "nodeType": "Evidence",
                        "sourceFile": src,
                        "startLine": line,
                    }
                )
    return citations[:20]


def _deterministic_explanation(intent: str, evidence_rows: List[Dict[str, Any]], entities: List[Dict[str, Any]]) -> str:
    if not evidence_rows:
        return "Insufficient evidence in the ingested Neo4j knowledge graph to answer this question."

    if intent == "multi_hop_impact":
        direct_up = [r for r in evidence_rows if r.get("direction") == "upstream" and r.get("impactKind") == "direct"]
        ind_up = [r for r in evidence_rows if r.get("direction") == "upstream" and r.get("impactKind") == "indirect"]
        direct_down = [r for r in evidence_rows if r.get("direction") == "downstream" and r.get("impactKind") == "direct"]
        ind_down = [r for r in evidence_rows if r.get("direction") == "downstream" and r.get("impactKind") == "indirect"]
        target_lbl = entities[0]["label"] if entities else "target"
        lines = [f"Multi-hop impact analysis for {target_lbl}:"]
        lines.append(f"- Direct upstream ({len(direct_up)}): {', '.join(f'{r['entity']} ({r['nodeType']})' for r in direct_up[:8]) or 'None'}")
        lines.append(f"- Indirect upstream ({len(ind_up)}): {', '.join(f'{r['entity']} ({r['distance']}h)' for r in ind_up[:8]) or 'None'}")
        lines.append(f"- Direct downstream ({len(direct_down)}): {', '.join(f'{r['entity']} ({r['nodeType']})' for r in direct_down[:8]) or 'None'}")
        lines.append(f"- Indirect downstream ({len(ind_down)}): {', '.join(f'{r['entity']} ({r['distance']}h)' for r in ind_down[:8]) or 'None'}")
        lines.append("Note: Static dependencies identify potential coupling and do not prove a runtime failure will occur.")
        return "\n".join(lines)

    if intent == "program_dependencies":
        upstream = {
            f"{r['upstreamEntity']} ({r['upstreamRel']} @ {r.get('upSourceFile')}:{r.get('upLine')})"
            for r in evidence_rows
            if r.get("upstreamEntity")
        }
        downstream = {
            f"{r['downstreamEntity']} ({r['downstreamRel']} @ {r.get('downSourceFile')}:{r.get('downLine')})"
            for r in evidence_rows
            if r.get("downstreamEntity")
        }
        target_lbl = entities[0]["label"] if entities else "target"
        parts = [f"Static graph dependencies for {target_lbl}:"]
        parts.append(
            f"- Upstream callers/readers: {', '.join(sorted(upstream)) if upstream else 'None recorded in ingested files.'}"
        )
        parts.append(
            f"- Downstream targets/rules: {', '.join(sorted(downstream)) if downstream else 'None recorded in ingested files.'}"
        )
        parts.append("Note: Static dependencies indicate structural coupling, not guaranteed runtime failure.")
        return "\n".join(parts)

    if intent == "file_dependencies":
        items = sorted(
            {
                f"{r['entity']} ({r['entityType']}) {r['operation']} {r['file']} @ {r.get('sourceFile')}:{r.get('startLine')}"
                for r in evidence_rows
                if r.get("entity")
            }
        )
        return "Verified file/table access paths from Neo4j:\n- " + "\n- ".join(items)

    if intent == "business_rules":
        items = sorted(
            {
                f"[{r['programId']} / {r.get('paragraph')}] {r['kind']} {r['condition']} ({r.get('sourceFile')}:{r.get('startLine')})"
                for r in evidence_rows
                if r.get("condition")
            }
        )
        return "Extracted COBOL conditional business rules:\n- " + "\n- ".join(items[:15])

    if intent == "variable_usage":
        items = sorted(
            {
                f"{r['variable']} (Level {r.get('level')}, {r.get('storageSection')}, PIC {r.get('picture') or 'GROUP'}) in {r['programId']}"
                + (f" — used by paragraph {r['usedByParagraph']} @ {r.get('sourceFile')}:{r.get('usageLine')}" if r.get("usedByParagraph") else " — no direct procedure usage edge")
                for r in evidence_rows
                if r.get("variable")
            }
        )
        return "Variable definition & usage evidence:\n- " + "\n- ".join(items[:15])

    if intent == "copybook_usage":
        items = sorted(
            {
                f"{r['programId']} INCLUDES Copybook {r['copybook']} ({r.get('sourceFile')}:{r.get('startLine')})"
                for r in evidence_rows
                if r.get("copybook")
            }
        )
        return "Verified COBOL Copybook inclusion relationships:\n- " + "\n- ".join(items[:20])

    if intent == "database_schema":
        lines = []
        for r in evidence_rows[:20]:
            if r.get("relation") == "REFERENCES":
                lines.append(
                    f"Table {r['table']} REFERENCES {r['relatedTable']} ({r.get('constraint') or 'FK'} @ {r.get('sourceFile')}:{r.get('startLine')})"
                )
            elif r.get("accessor"):
                lines.append(
                    f"{r['accessorType']} {r['accessor']} {r['operation']} Table {r['table']} [origin={r.get('origin')}] ({r.get('sourceFile')}:{r.get('startLine')})"
                )
            elif r.get("column"):
                pk = " PK" if r.get("isPrimaryKey") else ""
                lines.append(f"Column {r['table']}.{r['column']} : {r.get('dataType')}{pk}")
        return "Database Schema & Table Relationship Evidence:\n- " + "\n- ".join(dict.fromkeys(lines))

    if intent == "api_endpoints":
        lines = sorted(
            {
                f"{r['component']} ({r['componentType']}) {r['relation']} {r['endpoint']} ({r.get('sourceFile')}:{r.get('startLine')})"
                for r in evidence_rows
                if r.get("endpoint")
            }
        )
        return "Discovered API endpoints & entry points from Neo4j:\n- " + "\n- ".join(lines[:25])

    if intent == "landscape_overview":
        progs = sorted(
            {
                f"{r['system']} -> {r.get('programId') or r.get('program')} ({r.get('sourceFile')})"
                for r in evidence_rows
                if r.get("programId") or r.get("program")
            }
        )
        return "Ingested Enterprise Knowledge Graph Landscape:\n- " + "\n- ".join(progs)

    if intent == "program_combined":
        prog = entities[0]["label"] if entities else "Program"
        out_items = sorted(
            {
                f"{r['relType']} -> {r['targetName']} ({r['targetType']}) @ {r.get('sourceFile')}:{r.get('startLine')}"
                for r in evidence_rows
                if r.get("direction") == "outgoing" and r.get("targetName")
            }
        )
        in_items = sorted(
            {
                f"{r['upstreamEntity']} ({r['upstreamType']}) {r['relType']} -> {prog} @ {r.get('upSourceFile')}:{r.get('upLine')}"
                for r in evidence_rows
                if r.get("direction") == "incoming" and r.get("upstreamEntity")
            }
        )
        lines = [f"Combined dependencies and operations for {prog} from Neo4j:"]
        if out_items:
            lines.append("- Outgoing:\n  - " + "\n  - ".join(out_items[:20]))
        if in_items:
            lines.append("- Incoming:\n  - " + "\n  - ".join(in_items[:15]))
        lines.append("Note: Static dependencies identify structural coupling and do not prove a runtime failure will occur.")
        return "\n".join(lines)

    # program_summary
    rels = sorted(
        {
            f"{r['relType']} -> {r['targetName']} ({r['targetType']})"
            for r in evidence_rows
            if r.get("relType") and r.get("targetName")
        }
    )
    prog = entities[0]["label"] if entities else "Program"
    return f"Program {prog} structural summary from Neo4j:\n- " + ("\n- ".join(rels[:18]) if rels else "No outgoing structural edges found.")


ALLOWED_PLANNED_INTENTS = {
    "landscape_overview",
    "program_dependencies",
    "program_combined",
    "business_rules",
    "file_dependencies",
    "variable_usage",
    "multi_hop_impact",
    "copybook_usage",
    "database_schema",
    "api_endpoints",
    "program_summary",
    "unsupported",
}


async def _hybrid_plan_intent(
    ai: AIProvider,
    question: str,
    fallback_intent: str,
    tokens: List[str],
) -> Tuple[str, List[str]]:
    """Optionally refine ambiguous/tokenless queries using LLM JSON intent routing within an allowlist."""
    if ai.name == "none" or fallback_intent != "program_summary" or tokens:
        return fallback_intent, tokens
    planner_sys = (
        "You are a strict query-intent router for GraphTrace. "
        "Return JSON: {\"intent\": <one of allowed intents>, \"entities\": [<uppercase entity names>]}. "
        f"Allowed intents: {sorted(ALLOWED_PLANNED_INTENTS)}. Never output Cypher."
    )
    try:
        plan = await ai.generate_json(planner_sys, f"QUESTION: {question}")
        cand_intent = str(plan.get("intent") or "").strip()
        if cand_intent in ALLOWED_PLANNED_INTENTS:
            raw_ents = plan.get("entities") or []
            cand_tokens = [
                str(e).strip().upper()
                for e in raw_ents
                if isinstance(e, str) and 2 <= len(e.strip()) <= 64
            ]
            return cand_intent, cand_tokens[:5]
    except AIProviderError:
        pass
    return fallback_intent, tokens


async def run_nl_query(
    question: str,
    db: Neo4jManager,
    settings: Settings,
    provider: Optional[AIProvider] = None,
    project: Optional[str] = None,
) -> Dict[str, Any]:
    proj = project.strip().upper() if project and project.strip() else None
    cleaned = (question or "").strip()
    if len(cleaned) < 3:
        return {
            "question": question,
            "status": "ambiguous",
            "intent": "ambiguous",
            "approvedTemplate": "NONE",
            "resolvedEntities": [],
            "answer": "Please enter a clearer question naming a program, variable, file, or business rule.",
            "evidencePaths": [],
            "citations": [],
            "subgraph": {"nodes": [], "edges": []},
            "providerUsed": "none",
            "warning": None,
        }

    ai = provider or build_ai_provider(settings)
    intent, tokens = _detect_intent_and_tokens(cleaned)
    intent, tokens = await _hybrid_plan_intent(ai, cleaned, intent, tokens)

    # Resolve project/system names mentioned in the question so "overview of AEGIS_NODE" routes to landscape_overview
    if tokens:
        try:
            sys_rows = db.run_read(
                "MATCH (s:System) RETURN DISTINCT toUpper(coalesce(s.projectName, '')) AS p, toUpper(coalesce(s.name, '')) AS n"
            )
            known_projects = {
                str(val).strip()
                for row in sys_rows
                for val in (row.get("p"), row.get("n"))
                if val and str(val).strip()
            }
        except Exception:
            known_projects = set()
        if known_projects:
            matched_proj = [t for t in tokens if t in known_projects]
            if matched_proj:
                if proj is None:
                    proj = matched_proj[0]
                non_proj = [t for t in tokens if t not in known_projects]
                if not non_proj and (
                    intent == "program_summary"
                    or bool(re.search(r"\b(overview|landscape|architecture|structure|summarize|summary|explain|describe)\b", cleaned.lower()))
                ):
                    intent = "landscape_overview"
                    tokens = []
                elif intent in ("api_endpoints", "database_schema", "business_rules", "copybook_usage", "landscape_overview"):
                    tokens = non_proj

    if intent == "unsupported":
        return {
            "question": cleaned,
            "status": "unsupported",
            "intent": "unsupported",
            "approvedTemplate": "NONE",
            "resolvedEntities": [],
            "answer": (
                "This question is outside supported read-only COBOL knowledge graph exploration. "
                "Ask about programs, CALL/PERFORM dependencies, files, variables, or business rules."
            ),
            "evidencePaths": [],
            "citations": [],
            "subgraph": {"nodes": [], "edges": []},
            "providerUsed": "none",
            "warning": None,
        }

    preferred_types: Optional[List[str]] = None
    if intent == "copybook_usage":
        preferred_types = ["Copybook", "Program"]
    elif intent == "database_schema":
        preferred_types = ["Table", "View", "StoredProcedure", "Trigger", "Column", "Program", "Module", "Function"]
    elif intent == "file_dependencies":
        preferred_types = ["File", "Table", "View", "StoredProcedure", "Program", "Module", "Function"]
    elif intent in ("variable_usage", "multi_hop_impact"):
        preferred_types = ["Program", "Module", "Class", "Function", "Variable", "File", "Table", "Paragraph", "Section", "Endpoint"]
    elif intent in ("program_dependencies", "program_summary", "program_combined"):
        preferred_types = ["Program", "Module", "Class", "Function", "Endpoint", "File", "Table", "Variable"]
    elif intent == "business_rules":
        preferred_types = ["Program", "BusinessRule", "Rule"]

    resolved = _resolve_entities(db, tokens, preferred_types=preferred_types, project=proj)
    if not resolved and preferred_types:
        resolved = _resolve_entities(db, tokens, preferred_types=None, project=proj)

    if intent not in ("landscape_overview", "business_rules", "copybook_usage", "database_schema", "api_endpoints") and not resolved:
        return {
            "question": cleaned,
            "status": "insufficient_evidence",
            "intent": intent,
            "approvedTemplate": "NONE",
            "resolvedEntities": [],
            "answer": (
                f"Insufficient evidence: no matching entity for {tokens or ['your query']} was found in the ingested Neo4j graph. "
                "Verify the exact program, variable, or file name using Smart Entity Search."
            ),
            "evidencePaths": [],
            "citations": [],
            "subgraph": {"nodes": [], "edges": []},
            "providerUsed": "none",
            "warning": None,
        }

    exact_hits = [
        e
        for e in resolved
        if e["label"].upper() in tokens
        or (e["nodeType"] == "Program" and str(e["properties"].get("programId", "")).upper() in tokens)
    ]
    selected_entities = exact_hits if exact_hits else resolved

    if intent == "program_summary" and selected_entities and not any(e["nodeType"] == "Program" for e in selected_entities):
        top_type = selected_entities[0]["nodeType"]
        if top_type == "Copybook":
            intent = "copybook_usage"
        elif top_type in ("Table", "View", "StoredProcedure"):
            intent = "database_schema"
        elif top_type == "File":
            intent = "file_dependencies"
        elif top_type == "Variable":
            intent = "variable_usage"
        elif top_type in ("BusinessRule", "Rule"):
            intent = "business_rules"

    # Surface genuine ambiguity when a partial/prefix query (e.g., "0100") matches multiple distinct entities without an exact match
    if not exact_hits and len(selected_entities) > 3 and intent in ("variable_usage", "program_summary") and not any(e["nodeType"] == "Program" for e in selected_entities):
        names = ", ".join(f"{e['label']} ({e['nodeType']})" for e in selected_entities[:6])
        return {
            "question": cleaned,
            "status": "ambiguous",
            "intent": intent,
            "approvedTemplate": "NONE",
            "resolvedEntities": selected_entities[:6],
            "answer": f"Your query matched multiple entities ({names}). Specify the exact name or select one from Smart Entity Search.",
            "evidencePaths": [],
            "citations": [],
            "subgraph": {"nodes": selected_entities[:6], "edges": []},
            "providerUsed": "none",
            "warning": None,
        }

    template_name, subgraph, evidence_rows = _execute_approved_template(
        db, settings, intent, selected_entities, tokens, project=proj
    )
    citations = _build_citations(evidence_rows, selected_entities)

    if not evidence_rows:
        return {
            "question": cleaned,
            "status": "insufficient_evidence",
            "intent": intent,
            "approvedTemplate": template_name,
            "resolvedEntities": selected_entities,
            "answer": "No matching relationships or rules were found in the ingested Neo4j graph for that query.",
            "evidencePaths": [],
            "citations": citations,
            "subgraph": subgraph,
            "providerUsed": "none",
            "warning": None,
        }

    warning: Optional[str] = None
    provider_used = ai.name
    answer_text: str

    if ai.name == "none":
        answer_text = _deterministic_explanation(intent, evidence_rows, selected_entities)
        warning = "AI_PROVIDER is set to 'none'; displaying deterministic graph-grounded explanation."
    else:
        system_prompt = (
            "You are GraphTrace, an enterprise knowledge graph analyst. "
            "Answer the user's question in clear plain-English sentences or concise bullet points using ONLY the facts in EVIDENCE. "
            "Do NOT output JSON, YAML, or code blocks. "
            "Never invent programs, modules, variables, rules, file names, or line numbers. "
            "Do not claim static dependencies guarantee runtime failures. "
            "Cite source files and line numbers when present in EVIDENCE."
        )
        synth_limit = 12 if ai.name.startswith("ollama:") else 25
        compact_ev = [
            {k: v for k, v in row.items() if v is not None}
            for row in evidence_rows[:synth_limit]
        ]
        if len(evidence_rows) > synth_limit:
            warning = f"Evidence summary passed top {synth_limit} of {len(evidence_rows)} retrieved Neo4j rows to the AI synthesizer."
        user_prompt = (
            f"QUESTION: {cleaned}\n"
            f"APPROVED_TEMPLATE: {template_name}\n"
            f"EVIDENCE: {json.dumps(compact_ev, default=str)}"
        )
        try:
            res = await ai.generate_text(system_prompt, user_prompt)
            raw_text = res.text.strip()
            if raw_text.startswith("{") or raw_text.startswith("```json"):
                answer_text = _deterministic_explanation(intent, evidence_rows, selected_entities)
                provider_used = f"{res.provider}:{res.model}->plain-text-normalized"
            else:
                answer_text = raw_text
                provider_used = f"{res.provider}:{res.model}"
        except AIProviderError as exc:
            answer_text = _deterministic_explanation(intent, evidence_rows, selected_entities)
            provider_used = "deterministic-fallback"
            warning = f"AI provider unavailable ({exc}); returned deterministic graph-grounded summary."

    return {
        "question": cleaned,
        "status": "ok",
        "intent": intent,
        "approvedTemplate": template_name,
        "resolvedEntities": selected_entities,
        "answer": answer_text,
        "evidencePaths": evidence_rows[:25],
        "citations": citations,
        "subgraph": subgraph,
        "providerUsed": provider_used,
        "warning": warning,
    }
