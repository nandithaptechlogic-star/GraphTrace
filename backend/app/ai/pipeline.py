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
from app.graph.queries import _collect_subgraph, _serialize_node

APPROVED_TEMPLATES = {
    "PROGRAM_DEPENDENTS_AND_CALLS": "Find upstream callers and downstream dependencies for a Program",
    "PROGRAM_SUMMARY": "Retrieve Program structure (sections, paragraphs, files, calls, business rules)",
    "FILE_DEPENDENCIES": "Find Programs and Paragraphs that READ or WRITE a File/Table",
    "BUSINESS_RULES_LOOKUP": "Find BusinessRules applied by a Program or matching a topic",
    "VARIABLE_USAGE_AND_IMPACT": "Find where a Variable is defined, parent records, and Paragraphs using it",
    "LANDSCAPE_OVERVIEW": "Summarize Systems, Programs, and Files in the enterprise graph",
}

UNSUPPORTED_PATTERNS = (
    r"\b(delete|drop|create|merge|set|remove|detach|alter|insert|update)\b",
    r"\b(weather|stock price|recipe|joke|poem|president)\b",
)


def _detect_intent_and_tokens(question: str) -> Tuple[str, List[str]]:
    q = question.strip()
    ql = q.lower()

    for pat in UNSUPPORTED_PATTERNS:
        if re.search(pat, ql):
            return "unsupported", []

    # Extract candidate COBOL identifiers (including numeric-prefixed paragraphs like 0100 or 0200-DETERMINE-TIER)
    raw_tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_.\-]{1,40}", q)
    stop_words = {
        "which", "what", "where", "when", "who", "whom", "whose", "why", "how",
        "does", "do", "did", "are", "is", "was", "were", "be", "been", "being",
        "the", "this", "that", "these", "those", "there", "here", "any", "some",
        "me", "my", "you", "your", "we", "our", "it", "its", "they", "them",
        "can", "could", "would", "should", "will", "may", "might", "must",
        "program", "programs", "module", "modules", "cobol", "rule", "rules",
        "business", "variable", "variables", "field", "fields", "file", "files",
        "table", "tables", "database", "depend", "depends", "dependent",
        "dependency", "dependencies", "affect", "affected", "impact", "impacted",
        "change", "changes", "changed", "modify", "modified", "modifying",
        "read", "reads", "write", "writes", "call", "calls", "used", "uses", "use",
        "explain", "summarize", "summary", "tell", "show", "give", "find", "list",
        "describe", "about", "from", "into", "with", "relate", "related", "apply",
        "applied", "applies", "happens", "happen", "and", "or", "not", "in", "on",
        "to", "of", "for", "if", "all", "system", "systems", "graph", "please",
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

    if any(w in ql for w in ("rule", "rules", "eligibility", "interest", "discount", "overdraft", "condition")):
        return "business_rules", candidates
    if any(w in ql for w in ("variable", "field", "pic ", "data item", "used")) or any("-" in c for c in candidates):
        return "variable_usage", candidates
    if any(w in ql for w in ("file", "table", "dataset", "database", ".dat", ".rpt", "read", "write")):
        return "file_dependencies", candidates
    if any(w in ql for w in ("depend", "call", "caller", "upstream", "downstream", "impact", "affect", "break")):
        return "program_dependencies", candidates
    if any(w in ql for w in ("explain", "purpose", "what does", "summarize", "overview", "describe")):
        if not candidates and any(w in ql for w in ("system", "enterprise", "landscape", "all", "overview")):
            return "landscape_overview", []
        return "program_summary", candidates
    if candidates:
        return "program_summary", candidates
    return "unsupported", []


def _resolve_entities(db: Neo4jManager, tokens: List[str], preferred_types: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    if not tokens:
        return []
    found: Dict[str, Dict[str, Any]] = {}
    for tok in tokens[:5]:
        rows = db.run_read(
            """
            MATCH (n)
            WHERE ($types IS NULL OR size($types) = 0 OR coalesce(n.nodeType, labels(n)[0]) IN $types)
              AND (
                toUpper(coalesce(n.name, '')) = $tok
                OR toUpper(coalesce(n.programId, '')) = $tok
                OR toUpper(coalesce(n.name, '')) CONTAINS $tok
                OR toUpper(coalesce(n.condition, '')) CONTAINS $tok
              )
            RETURN n
            ORDER BY CASE WHEN toUpper(coalesce(n.name, '')) = $tok THEN 0 ELSE 1 END,
                     coalesce(n.nodeType, labels(n)[0]), n.name
            LIMIT 12
            """,
            {"tok": tok, "types": preferred_types or []},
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
) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
    """Select and run an approved parameterized Cypher template. Returns (template_name, subgraph, evidence_rows)."""
    max_nodes = min(80, settings.graph_max_nodes)

    if intent == "landscape_overview":
        template = "LANDSCAPE_OVERVIEW"
        rows = db.run_read(
            """
            MATCH (s:System)-[r1:CONTAINS_PROGRAM]->(p:Program)
            OPTIONAL MATCH (p)-[r2:CALLS|READS|WRITES]->(t)
            RETURN s, r1, p, r2, t
            LIMIT 80
            """
        )
        ev = [
            {
                "system": r["s"].get("name"),
                "program": r["p"].get("programId"),
                "sourceFile": r["p"].get("sourceFile"),
                "rel": r["r2"].type if r.get("r2") else None,
                "target": r["t"].get("name") if r.get("t") else None,
            }
            for r in rows
        ]
        return template, _collect_subgraph(rows, max_nodes), ev

    if intent == "program_dependencies":
        template = "PROGRAM_DEPENDENTS_AND_CALLS"
        target_ids = [e["id"] for e in entities if e["nodeType"] in ("Program", "File", "Variable")]
        if not target_ids:
            return template, {"nodes": [], "edges": []}, []
        rows = db.run_read(
            """
            MATCH (target) WHERE target.id IN $ids
            OPTIONAL MATCH (up)-[r_up:CALLS|READS|WRITES|USES*1..3]->(target)
            OPTIONAL MATCH (target)-[r_down:CALLS|READS|WRITES|APPLIES|DEFINES*1..2]->(down)
            RETURN target, r_up, up, r_down, down
            LIMIT 80
            """,
            {"ids": target_ids[:3]},
        )
        ev_rows = db.run_read(
            """
            MATCH (target) WHERE target.id IN $ids
            OPTIONAL MATCH (caller)-[ru:CALLS|READS|WRITES|USES]->(target)
            OPTIONAL MATCH (target)-[rd:CALLS|READS|WRITES|APPLIES]->(callee)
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
        # Re-collect clean 1-hop + path nodes for visualization
        vis_rows = db.run_read(
            """
            MATCH (target) WHERE target.id IN $ids
            OPTIONAL MATCH (caller)-[ru:CALLS|READS|WRITES|USES]->(target)
            OPTIONAL MATCH (target)-[rd:CALLS|READS|WRITES|APPLIES]->(callee)
            RETURN target, ru, caller, rd, callee
            LIMIT 80
            """,
            {"ids": target_ids[:3]},
        )
        return template, _collect_subgraph(vis_rows, max_nodes), ev_rows

    if intent == "file_dependencies":
        template = "FILE_DEPENDENCIES"
        file_ids = [e["id"] for e in entities if e["nodeType"] == "File"]
        if not file_ids:
            return template, {"nodes": [], "edges": []}, []
        rows = db.run_read(
            """
            MATCH (p)-[r:READS|WRITES]->(f:File)
            WHERE f.id IN $ids AND (p:Program OR p:Paragraph)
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
                "file": r["f"].get("name"),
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
            WHERE br:BusinessRule OR br:Rule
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
            {"progs": prog_names, "rids": rule_ids, "tokens": expanded_tokens},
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
    prog_ids = [e["id"] for e in entities if e["nodeType"] == "Program"]
    if not prog_ids:
        return template, {"nodes": [], "edges": []}, []
    rows = db.run_read(
        """
        MATCH (p:Program) WHERE p.id IN $ids
        OPTIONAL MATCH (p)-[r:DEFINES|CALLS|READS|WRITES|APPLIES]->(t)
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
        src = row.get("sourceFile") or row.get("upSourceFile") or row.get("downSourceFile") or row.get("targetFile")
        line = row.get("startLine") or row.get("upLine") or row.get("downLine") or row.get("usageLine")
        name = row.get("programId") or row.get("upstreamEntity") or row.get("targetName") or row.get("variable") or row.get("file")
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

    if intent == "landscape_overview":
        progs = sorted({f"{r['system']} -> {r['program']} ({r.get('sourceFile')})" for r in evidence_rows if r.get("program")})
        return "Ingested Enterprise Knowledge Graph Landscape:\n- " + "\n- ".join(progs)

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


async def run_nl_query(
    question: str,
    db: Neo4jManager,
    settings: Settings,
    provider: Optional[AIProvider] = None,
) -> Dict[str, Any]:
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
    if intent == "file_dependencies":
        preferred_types = ["File", "Table"]
    elif intent == "variable_usage":
        preferred_types = ["Variable", "Paragraph", "Section", "Function"]
    elif intent in ("program_dependencies", "program_summary"):
        preferred_types = ["Program", "File", "Table", "Variable"]
    elif intent == "business_rules":
        preferred_types = ["Program", "BusinessRule", "Rule"]

    resolved = _resolve_entities(db, tokens, preferred_types=preferred_types)
    if not resolved and preferred_types:
        resolved = _resolve_entities(db, tokens, preferred_types=None)

    if intent != "landscape_overview" and intent != "business_rules" and not resolved:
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
        db, settings, intent, selected_entities, tokens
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
            "You are CogniVex, an enterprise COBOL knowledge graph analyst. "
            "Answer the user's question in clear plain-English sentences or concise bullet points using ONLY the facts in EVIDENCE. "
            "Do NOT output JSON, YAML, or code blocks. "
            "Never invent programs, variables, rules, file names, or line numbers. "
            "Do not claim static dependencies guarantee runtime failures. "
            "Cite source files and line numbers when present in EVIDENCE."
        )
        compact_ev = [
            {k: v for k, v in row.items() if v is not None}
            for row in evidence_rows[:12]
        ]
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
