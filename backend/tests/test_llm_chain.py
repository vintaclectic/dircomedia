"""The text-model door: reasoning is switched off on OpenRouter, and the retired model is gone."""
import asyncio
import json

import httpx

from app.services import llm


def test_default_chain_drops_retired_ultra_model():
    assert "nemotron-3-ultra" not in llm.DEFAULT_CHAIN
    assert llm.DEFAULT_CHAIN.split(",")[0] == "openrouter:nvidia/nemotron-3.5-lightning:free"


def test_openrouter_request_turns_reasoning_off(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x" * 40)
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await llm._ask(client, "openrouter", "nvidia/nemotron-3.5-lightning:free", "sys", "p", 3000)

    text = asyncio.run(run())
    assert seen["body"]["reasoning"] == {"effort": "none"}
    assert seen["body"]["max_tokens"] == 3000
    assert llm.parse_json(text) == {"ok": True}


def test_empty_reasoning_reply_is_a_refusal_that_moves_on(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x" * 40)
    monkeypatch.setenv("LLM_CHAIN", "openrouter:a/model:free,ollama:qwen2.5:3b")
    calls = []

    async def fake_ask(client, vendor, model, system, prompt, max_tokens):
        calls.append(f"{vendor}:{model}")
        return "" if vendor == "openrouter" else '{"ok": true}'

    monkeypatch.setattr(llm, "_ask", fake_ask)
    out, used = asyncio.run(llm.complete("sys", "p", want_json=True))
    assert out == {"ok": True}
    assert used == "ollama:qwen2.5:3b"
    assert calls == ["openrouter:a/model:free", "ollama:qwen2.5:3b"]


def test_model_that_requires_reasoning_is_asked_again_without_it(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "x" * 40)
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if "reasoning" in bodies[-1]:
            return httpx.Response(400, json={"error": {"message": "Reasoning is mandatory for this endpoint and cannot be disabled."}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await llm._ask(client, "openrouter", "z-ai/glm-5.3:free", "sys", "p", 3000)

    assert asyncio.run(run()) == "OK"
    assert len(bodies) == 2 and "reasoning" not in bodies[1]
