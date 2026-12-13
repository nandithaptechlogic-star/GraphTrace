"""Day 4 verification tests: controlled AI pipeline, grounding, safety, and fallback."""

from app.ai.pipeline import run_nl_query
from app.ai.providers import AIProvider, AIProviderError, DisabledAIProvider
from app.config import get_settings
from app.main import app, db_manager
from tests.auth_helper import authenticated_client


client = authenticated_client(app, role="viewer")


def test_nl_query_live_ollama_grounded():
    resp = client.post(
        "/api/ai/query",
        json={"question": "Which programs depend on AUDITLOG?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["approvedTemplate"] == "PROGRAM_DEPENDENTS_AND_CALLS"
    assert any(e["label"] == "AUDITLOG" for e in data["resolvedEntities"])
    assert len(data["citations"]) >= 1
    assert len(data["subgraph"]["nodes"]) >= 2
    # Grounded answer must reference at least one actual caller from Neo4j
    ans_upper = data["answer"].upper()
    assert any(prog in ans_upper for prog in ("ACCTMGR", "RATECALC", "RPTGEN"))


def test_nl_query_business_rules_and_file_deps():
    r_rules = client.post(
        "/api/ai/query",
        json={"question": "Which business rules apply in RATECALC?"},
    )
    assert r_rules.status_code == 200
    d_rules = r_rules.json()
    assert d_rules["status"] == "ok"
    assert d_rules["approvedTemplate"] == "BUSINESS_RULES_LOOKUP"
    assert len(d_rules["evidencePaths"]) >= 4

    r_file = client.post(
        "/api/ai/query",
        json={"question": "Which programs read or write LOANLEDG.DAT?"},
    )
    assert r_file.status_code == 200
    d_file = r_file.json()
    assert d_file["status"] == "ok"
    assert d_file["approvedTemplate"] == "FILE_DEPENDENCIES"
    ans_upper = d_file["answer"].upper()
    assert "ACCTMGR" in ans_upper and "RPTGEN" in ans_upper


def test_unsupported_ambiguous_and_insufficient_evidence():
    r_mut = client.post("/api/ai/query", json={"question": "DELETE all Program nodes in Neo4j"})
    assert r_mut.status_code == 200
    assert r_mut.json()["status"] == "unsupported"
    assert r_mut.json()["approvedTemplate"] == "NONE"

    r_short = client.post("/api/ai/query", json={"question": "hi"})
    assert r_short.status_code == 200
    assert r_short.json()["status"] == "ambiguous"

    r_missing = client.post("/api/ai/query", json={"question": "Tell me about unknown_entity_xyz"})
    assert r_missing.status_code == 200
    assert r_missing.json()["status"] == "insufficient_evidence"
    assert r_missing.json()["resolvedEntities"] == []

    r_ambig = client.post("/api/ai/query", json={"question": "Where is 0100 used?"})
    assert r_ambig.status_code == 200
    assert r_ambig.json()["status"] == "ambiguous"
    assert len(r_ambig.json()["resolvedEntities"]) >= 4

    r_acct = client.post("/api/ai/query", json={"question": "Which programs depend on ACCTMGR?"})
    assert r_acct.status_code == 200
    d_acct = r_acct.json()
    assert d_acct["status"] == "ok"
    assert [e["id"] for e in d_acct["resolvedEntities"]] == ["prog:DEFAULT:ACCTMGR"]
    assert "BATCHSET" in d_acct["answer"].upper()

    r_interest = client.post("/api/ai/query", json={"question": "Where is the interest rule applied?"})
    assert r_interest.status_code == 200
    assert r_interest.json()["status"] == "ok"
    assert r_interest.json()["approvedTemplate"] == "BUSINESS_RULES_LOOKUP"
    assert "RATECALC" in r_interest.json()["answer"].upper()


class _FailingProvider(AIProvider):
    name = "failing-mock"
    model = "none"

    async def generate_text(self, system_prompt: str, user_prompt: str):
        raise AIProviderError("Simulated AI timeout")

    async def generate_json(self, system_prompt: str, user_prompt: str):
        raise AIProviderError("Simulated AI timeout")


def test_ai_failure_fallback_preserves_grounded_answer():
    import asyncio

    settings = get_settings()
    res1 = asyncio.run(
        run_nl_query(
            "Where is CUST-CREDIT-SCORE used?",
            db=db_manager,
            settings=settings,
            provider=_FailingProvider(),
        )
    )
    assert res1["status"] == "ok"
    assert res1["providerUsed"] == "deterministic-fallback"
    assert "Simulated AI timeout" in (res1["warning"] or "")
    assert "CUST-CREDIT-SCORE" in res1["answer"].upper()

    res2 = asyncio.run(
        run_nl_query(
            "Which programs read or write LOANLEDG.DAT?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert res2["status"] == "ok"
    assert "ACCTMGR" in res2["answer"].upper()


def test_stage6_copybook_and_database_schema_ai_templates():
    import asyncio

    # Ensure both COBOL samples and SQL DDL schema are loaded (idempotent)
    seed = authenticated_client(app, role="operator").post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200

    settings = get_settings()
    r_copy = asyncio.run(
        run_nl_query(
            "Which programs use copybook CUSTCOPY?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert r_copy["status"] == "ok"
    assert r_copy["approvedTemplate"] == "COPYBOOK_USAGE"
    assert "ACCTMGR" in r_copy["answer"].upper()

    r_fk = asyncio.run(
        run_nl_query(
            "Which tables have foreign key references to CUSTOMER_TBL?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert r_fk["status"] == "ok"
    assert r_fk["approvedTemplate"] == "DATABASE_SCHEMA_INFO"
    assert "ACCOUNT_MASTER" in r_fk["answer"].upper()


def test_priority4_combined_call_and_read_and_landscape_citations():
    import asyncio

    seed = authenticated_client(app, role="operator").post("/api/ingest/samples", data={"include_schemas": "true"})
    assert seed.status_code == 200
    settings = get_settings()

    # Combined multi-facet question: must include BOTH CALLS and READS evidence for BATCHSET
    r_comb = asyncio.run(
        run_nl_query(
            "What does BATCHSET call and read?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert r_comb["status"] == "ok"
    assert r_comb["approvedTemplate"] == "PROGRAM_CAPABILITIES_AND_DEPENDENCIES"
    ans_upper = r_comb["answer"].upper()
    assert "RPTGEN" in ans_upper or "ACCTMGR" in ans_upper
    assert "DAILYTXN.DAT" in ans_upper
    assert len(r_comb["citations"]) >= 2

    # Landscape overview must populate citations (fixing program vs programId mismatch)
    r_land = asyncio.run(
        run_nl_query(
            "What are the main applications and structure in this repository?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert r_land["status"] == "ok"
    assert r_land["approvedTemplate"] == "LANDSCAPE_OVERVIEW"
    assert len(r_land["citations"]) >= 1
    assert any(c.get("sourceFile") for c in r_land["citations"])

    # Enterprise overview wording ("overview" must never collide with SQL "view", "enterprise" is stopword)
    r_ent = asyncio.run(
        run_nl_query(
            "Give me an overview of the enterprise application.",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert r_ent["status"] == "ok"
    assert r_ent["approvedTemplate"] == "LANDSCAPE_OVERVIEW"

    # Copybook phrasing via "include" verb
    r_inc = asyncio.run(
        run_nl_query(
            "Which programs include LOANCOPY?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert r_inc["status"] == "ok"
    assert r_inc["approvedTemplate"] == "COPYBOOK_USAGE"
    assert "ACCTMGR" in r_inc["answer"].upper()


def test_system_overview_exist_phrasing_routes_to_landscape():
    import asyncio

    settings = get_settings()
    res = asyncio.run(
        run_nl_query(
            "What systems and applications exist in this repository?",
            db=db_manager,
            settings=settings,
            provider=DisabledAIProvider(),
        )
    )
    assert res["status"] == "ok"
    assert res["intent"] == "landscape_overview"
    assert res["approvedTemplate"] == "LANDSCAPE_OVERVIEW"
    assert len(res["citations"]) >= 1
    assert any(sys_name in res["answer"].upper() for sys_name in ("ACCOUNT", "LOAN", "BATCH", "RATE"))
