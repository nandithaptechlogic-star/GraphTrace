"""Part F verification tests: Gemini/OpenAI-compatible providers, hybrid intent planner, and fallback safety."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.ai.pipeline import _hybrid_plan_intent, run_nl_query
from app.ai.providers import AIProvider, AIProviderError, AIResponse, GeminiProvider, OpenAICompatibleProvider
from app.config import get_settings
from app.main import app, db_manager
from tests.auth_helper import authenticated_client


class _FakePlannerProvider(AIProvider):
    def __init__(self, plan_payload: dict, text_reply: str = "Grounded summary.") -> None:
        self.name = "mock:planner"
        self.model = "planner"
        self._plan = plan_payload
        self._text = text_reply

    async def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        return self._plan

    async def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        return AIResponse(text=self._text, provider="mock", model="planner")


def test_hybrid_intent_planner_allowlist_and_injection_guard():
    op = authenticated_client(app, role="operator")
    assert op.post("/api/ingest/samples", data={"include_schemas": "true"}).status_code == 200

    # 1. Valid allowlisted intent routed via hybrid planner
    p_valid = _FakePlannerProvider({"intent": "database_schema", "entities": ["CUSTOMER_TBL"]})
    res = asyncio.run(
        run_nl_query(
            "help me inspect customer storage layout",
            db=db_manager,
            settings=get_settings(),
            provider=p_valid,
        )
    )
    assert res["status"] == "ok"
    assert res["approvedTemplate"] == "DATABASE_SCHEMA_INFO"

    # 2. Disallowed/Cypher-injection intent rejected safely
    p_evil = _FakePlannerProvider({"intent": "MATCH (n) DETACH DELETE n", "entities": []})
    intent, tokens = asyncio.run(_hybrid_plan_intent(p_evil, "anything", "program_summary", []))
    assert intent == "program_summary"
    assert tokens == []


def test_gemini_and_openai_providers_validation_and_http_handling(monkeypatch):
    # Missing API keys raise clear AIProviderError
    with pytest.raises(AIProviderError):
        asyncio.run(GeminiProvider("", "gemini-2.5-flash", 5.0).generate_text("sys", "usr"))
    with pytest.raises(AIProviderError):
        asyncio.run(OpenAICompatibleProvider("https://api.openai.com/v1", "", "gpt-4o-mini", 5.0).generate_text("sys", "usr"))

    class _MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            req = httpx.Request("POST", url)
            if "generativelanguage.googleapis.com" in url:
                return httpx.Response(
                    200,
                    request=req,
                    json={"candidates": [{"content": {"parts": [{"text": "Gemini grounded answer"}]}}]},
                )
            return httpx.Response(
                200,
                request=req,
                json={"choices": [{"message": {"content": json.dumps({"intent": "landscape_overview", "entities": []})}}]},
            )

    monkeypatch.setattr(httpx, "AsyncClient", _MockAsyncClient)
    g_res = asyncio.run(GeminiProvider("fake-key", "gemini-2.5-flash", 5.0).generate_text("sys", "usr"))
    assert g_res.provider == "gemini"
    assert "Gemini grounded answer" in g_res.text

    o_res = asyncio.run(
        OpenAICompatibleProvider("https://api.openai.com/v1", "fake-key", "gpt-4o-mini", 5.0).generate_json("sys", "usr")
    )
    assert o_res["intent"] == "landscape_overview"


def test_project_overview_routes_to_landscape_without_false_ambiguity():
    class _FakeNode(dict):
        def __init__(self, nid: str, labels_set: set[str], props: dict) -> None:
            super().__init__(props)
            self.id = nid
            self.element_id = nid
            self.labels = labels_set

    sys_node = _FakeNode(
        "sys:AEGIS_NODE",
        {"System"},
        {"id": "sys:AEGIS_NODE", "name": "AEGIS_NODE", "nodeType": "System", "projectName": "AEGIS_NODE"},
    )
    mod_node = _FakeNode(
        "mod:AEGIS_NODE:main",
        {"Module"},
        {
            "id": "mod:AEGIS_NODE:main",
            "name": "aegis_server.app.main",
            "nodeType": "Module",
            "projectName": "AEGIS_NODE",
            "sourceFile": "aegis_node/aegis_server/app/main.py",
            "startLine": 1,
        },
    )

    class _FakeRel:
        type = "CONTAINS"

        def get(self, key, default=None):
            return None

    class _StubDB:
        def run_read(self, cypher, params=None):
            if "MATCH (s:System) RETURN DISTINCT" in cypher:
                return [{"p": "AEGIS_NODE", "n": "AEGIS_NODE"}]
            if "MATCH (s:System)-[r1:CONTAINS_PROGRAM|CONTAINS]->(p)" in cypher:
                assert (params or {}).get("proj") == "AEGIS_NODE"
                return [{"s": sys_node, "r1": _FakeRel(), "p": mod_node, "r2": None, "t": None}]
            raise AssertionError(f"Unexpected cypher query: {cypher}")

    res = asyncio.run(
        run_nl_query(
            "Give an overview of AEGIS_NODE",
            db=_StubDB(),  # type: ignore[arg-type]
            settings=get_settings(),
            provider=_FakePlannerProvider({}, text_reply="AEGIS_NODE contains aegis_server.app.main."),
        )
    )
    assert res["status"] == "ok"
    assert res["intent"] == "landscape_overview"
    assert res["approvedTemplate"] == "LANDSCAPE_OVERVIEW"
    assert "aegis_server.app.main" in res["answer"]
