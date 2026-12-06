"""语言渲染层：只把「行为指令」写成话，不参与决策。零依赖（urllib）。"""
from __future__ import annotations

import json
import urllib.request

from . import config

RENDERER_SYSTEM = (
    "你是语言渲染器。根据 JSON 指令，用中文写她此刻会说出口的话。\n"
    "规则：只写台词，不要旁白，不要解释，不要加引号。最多两句。口语，可以有省略号。\n"
    "不要添加意图之外的信息，不要替她做决定。"
)

THOUGHT_SYSTEM = (
    "写一句她心里的想法。第一人称，口语，不超过三十个字。\n"
    "这句话不会给对方看。不要解释，不要加引号，不要写成台词。"
)


def _chat(system: str, user: str, max_tokens: int, temperature: float) -> str | None:
    provider = config.provider()
    if not provider or not provider.online:
        return None
    payload = {
        "model": provider.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(
        f"{provider.base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
        text = (data["choices"][0]["message"]["content"] or "").strip()
        return text or None
    except Exception:
        return None


def render(intent: dict, memories: list[str]) -> str | None:
    return _chat(
        RENDERER_SYSTEM,
        json.dumps({"intent": intent, "memory": memories}, ensure_ascii=False),
        max_tokens=120,
        temperature=0.9,
    )


def think(intent: dict, memories: list[str]) -> str | None:
    return _chat(
        THOUGHT_SYSTEM,
        json.dumps({"intent": intent, "memory": memories}, ensure_ascii=False),
        max_tokens=80,
        temperature=0.8,
    )
