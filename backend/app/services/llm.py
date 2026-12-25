"""One door to every text model, in order, until one answers.

Measured 2026-12-17: OpenRouter had retired the configured Hermes model, Anthropic had no
credit and OpenAI billing was inactive, so every draft in the app failed. No vendor is the
only path now. Free models come first; the last rung is the box's own Ollama.

LLM_CHAIN (backend/.env) overrides the order: comma-separated `vendor:model`.
"""
import json
import logging
import os
import re
from pathlib import Path

import httpx

log = logging.getLogger("dircomedia.llm")

try:  # celery forks do not inherit .env; pydantic reads it into Settings, not os.environ
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
except Exception:
    pass

DEFAULT_CHAIN = (
    "openrouter:nvidia/nemotron-3.5-lightning:free,"
    "openrouter:z-ai/glm-5.3:free,"
    "openrouter:google/gemma-4-31b-it:free,"
    "openrouter:google/gemma-4-26b-a4b-it:free,"
    "anthropic:claude-haiku-5-5,"
    "openai:gpt-4o-mini,"
    "ollama:qwen2.5:3b"
)
KEYS = {"openrouter": "OPENROUTER_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}


class NoModelAvailable(RuntimeError):
    """Every rung refused. The message lists what each one said."""


def chain() -> list[tuple[str, str]]:
    raw = os.environ.get("LLM_CHAIN", "").strip() or DEFAULT_CHAIN
    rungs = [tuple(part.strip().split(":", 1)) for part in raw.split(",") if ":" in part]
    return [(v, m) for v, m in rungs if v == "ollama" or len(os.environ.get(KEYS.get(v, ""), "")) > 10]


async def _ask(client: httpx.AsyncClient, vendor: str, model: str, system: str, prompt: str, max_tokens: int) -> str:
    chat = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    if vendor == "anthropic":
        r = await client.post("https://api.anthropic.com/v1/messages",
                              headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                              json={"model": model, "max_tokens": max_tokens, "system": system, "messages": chat[1:]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])
    if vendor == "ollama":
        base = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
        r = await client.post(f"{base}/api/chat", json={"model": model, "messages": chat, "stream": False,
                                                        "options": {"num_predict": max_tokens}})
        r.raise_for_status()
        return r.json()["message"]["content"]
    base = {"openrouter": "https://openrouter.ai/api/v1", "openai": "https://api.openai.com/v1"}[vendor]
    body = {"model": model, "max_tokens": max_tokens, "messages": chat}
    if vendor == "openrouter":
        # Reasoning models otherwise spend the whole budget thinking and return empty content
        # (measured 2026-12-25: nemotron-3.5-lightning, 3500 and 8000 tokens, content 0, finish=length).
        body["reasoning"] = {"effort": "none"}
    r = await client.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {os.environ[KEYS[vendor]]}"},
                          json=body)
    if r.status_code == 400 and "reasoning" in body and "reasoning" in r.text.lower():
        # Some models refuse to run without it ("Reasoning is mandatory", measured on glm-5.3).
        del body["reasoning"]
        r = await client.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {os.environ[KEYS[vendor]]}"},
                              json=body)
    r.raise_for_status()
    body = r.json()
    if body.get("error"):  # OpenRouter reports some upstream failures inside a 200
        raise RuntimeError(str(body["error"].get("message", body["error"]))[:200])
    return body["choices"][0]["message"].get("content") or ""


def parse_json(text: str) -> dict:
    """The first complete JSON object in a reply, however it was wrapped."""
    start = text.find("{")
    while start != -1:
        try:
            value, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
        start = text.find("{", start + 1)
    raise ValueError("no JSON object in the reply")


async def complete(system: str, prompt: str, max_tokens: int = 4000, want_json: bool = False):
    """(text or dict, "vendor:model"). An unusable reply counts as a refusal and moves on."""
    said = []
    async with httpx.AsyncClient(timeout=150) as client:
        for vendor, model in chain():
            try:
                # Reasoning models spend this budget before they write, so never starve it.
                text = await _ask(client, vendor, model, system, prompt, max(max_tokens, 3000))
                text = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.I).strip()
                if not text:
                    raise ValueError("empty reply")
                return (parse_json(text) if want_json else text), f"{vendor}:{model}"
            except Exception as e:
                code = getattr(getattr(e, "response", None), "status_code", "")
                said.append(f"{vendor}:{model} {code or type(e).__name__}")
                log.warning("model rung failed: %s", said[-1])
    raise NoModelAvailable("No text model answered. " + "; ".join(said))
