"""Provider-independent LLM adapter supporting local Ollama and hosted APIs."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Dict, Optional

import httpx

from app.config import Settings


class AIProviderError(RuntimeError):
    """Raised when an AI provider fails, times out, or returns malformed output."""


@dataclass
class AIResponse:
    text: str
    provider: str
    model: str


class AIProvider:
    name: str = "none"
    model: str = "none"

    async def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        raise NotImplementedError

    async def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raise NotImplementedError


class OllamaProvider(AIProvider):
    def __init__(self, base_url: str, model: str, timeout_sec: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_sec = timeout_sec
        self.name = f"ollama:{model}"

    async def _post(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(f"{self.base_url}/api/generate", json=payload)
                resp.raise_for_status()
                return resp.json()
        except httpx.TimeoutException as exc:
            raise AIProviderError(f"Ollama timed out after {self.timeout_sec}s.") from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(f"Ollama request failed: {exc}") from exc

    async def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        data = await self._post(
            {
                "model": self.model,
                "system": system_prompt,
                "prompt": user_prompt,
                "stream": False,
                "keep_alive": "10m",
                "options": {"temperature": 0.1, "num_predict": 220, "num_ctx": 2048},
            }
        )
        text = (data.get("response") or "").strip()
        if not text:
            raise AIProviderError("Ollama returned an empty response.")
        return AIResponse(text=text, provider="ollama", model=self.model)

    async def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        data = await self._post(
            {
                "model": self.model,
                "system": system_prompt,
                "prompt": user_prompt,
                "stream": False,
                "keep_alive": "10m",
                "format": "json",
                "options": {"temperature": 0.0, "num_predict": 96, "num_ctx": 1536},
            }
        )
        raw = (data.get("response") or "").strip()
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIProviderError(f"Ollama returned malformed JSON: {raw[:160]}") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("Ollama JSON output must be an object.")
        return parsed


class OpenAICompatibleProvider(AIProvider):
    def __init__(self, base_url: str, api_key: str, model: str, timeout_sec: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_sec = timeout_sec
        self.name = f"openai_compatible:{model}"

    async def _chat(self, system_prompt: str, user_prompt: str, json_mode: bool) -> str:
        if not self.api_key:
            raise AIProviderError("HOSTED_AI_API_KEY is not configured.")
        payload: Dict[str, Any] = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
                resp.raise_for_status()
                body = resp.json()
        except httpx.TimeoutException as exc:
            raise AIProviderError(f"Hosted AI timed out after {self.timeout_sec}s.") from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(f"Hosted AI request failed: {exc}") from exc

        try:
            return body["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, AttributeError) as exc:
            raise AIProviderError("Hosted AI returned unexpected response structure.") from exc

    async def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        text = await self._chat(system_prompt, user_prompt, json_mode=False)
        return AIResponse(text=text, provider="openai_compatible", model=self.model)

    async def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raw = await self._chat(system_prompt, user_prompt, json_mode=True)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIProviderError("Hosted AI returned malformed JSON.") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("Hosted AI JSON output must be an object.")
        return parsed


class GeminiProvider(AIProvider):
    def __init__(self, api_key: str, model: str, timeout_sec: float) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_sec = timeout_sec
        self.name = f"gemini:{model}"

    async def _call(self, system_prompt: str, user_prompt: str, json_mode: bool) -> str:
        if not self.api_key:
            raise AIProviderError("GEMINI_API_KEY is not configured.")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload: Dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        fallback_models = [self.model]
        if self.model != "gemini-2.5-flash":
            fallback_models.append("gemini-2.5-flash")

        last_err: Exception | None = None
        body: Dict[str, Any] = {}
        async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
            for candidate_model in fallback_models:
                candidate_url = f"https://generativelanguage.googleapis.com/v1beta/models/{candidate_model}:generateContent"
                try:
                    resp = await client.post(candidate_url, headers={"x-goog-api-key": self.api_key}, json=payload)
                    if resp.status_code in (404, 503) and candidate_model != fallback_models[-1]:
                        continue
                    resp.raise_for_status()
                    body = resp.json()
                    break
                except httpx.TimeoutException as exc:
                    last_err = AIProviderError(f"Gemini timed out after {self.timeout_sec}s.")
                    if candidate_model == fallback_models[-1]:
                        raise last_err from exc
                except httpx.HTTPError as exc:
                    safe_msg = str(exc).replace(self.api_key, "<REDACTED>")
                    last_err = AIProviderError(f"Gemini request failed: {safe_msg}")
                    if candidate_model == fallback_models[-1]:
                        raise last_err from exc
            else:
                raise last_err or AIProviderError("Gemini request failed.")

        try:
            parts = body["candidates"][0]["content"]["parts"]
            text_parts = [
                p["text"].strip()
                for p in parts
                if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")
            ]
            combined = "\n".join(t for t in text_parts if t)
            if not combined:
                raise AIProviderError("Gemini returned empty response parts.")
            return combined
        except (KeyError, IndexError, AttributeError, TypeError) as exc:
            raise AIProviderError("Gemini returned unexpected response structure.") from exc

    async def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        text = await self._call(system_prompt, user_prompt, json_mode=False)
        return AIResponse(text=text, provider="gemini", model=self.model)

    async def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raw = await self._call(system_prompt, user_prompt, json_mode=True)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIProviderError("Gemini returned malformed JSON.") from exc
        if not isinstance(parsed, dict):
            raise AIProviderError("Gemini JSON output must be an object.")
        return parsed


class DisabledAIProvider(AIProvider):
    name = "none"
    model = "deterministic"

    async def generate_text(self, system_prompt: str, user_prompt: str) -> AIResponse:
        raise AIProviderError("AI provider is disabled (AI_PROVIDER=none).")

    async def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        raise AIProviderError("AI provider is disabled (AI_PROVIDER=none).")


def build_ai_provider(settings: Settings) -> AIProvider:
    mode = settings.ai_provider.strip().lower()
    if mode == "ollama":
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model, settings.ai_timeout_sec)
    if mode == "openai_compatible":
        return OpenAICompatibleProvider(
            settings.hosted_ai_base_url,
            settings.hosted_ai_api_key,
            settings.hosted_ai_model,
            settings.ai_timeout_sec,
        )
    if mode == "gemini":
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model, settings.ai_timeout_sec)
    return DisabledAIProvider()
