"""语言渲染层：只把「行为指令」写成话，不参与决策。零依赖（urllib）。"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import config

RENDERER_SYSTEM = (
    "你是语言渲染器。根据 JSON 指令，用中文写她此刻会说出口的话。\n"
    "规则：只写台词，不要旁白，不要解释，不要加引号。最多两句。口语，可以有省略号。\n"
    "不要添加意图之外的信息，不要替她做决定。"
)


def render(intent: dict, memories: list[str]) -> str | None:
    if not config.ONLINE:
        return None

    payload = {
        "model": config.DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": RENDERER_SYSTEM},
            {"role": "user", "content": json.dumps(
                {"intent": intent, "memory": memories}, ensure_ascii=False)},
        ],
        "temperature": 0.9,
        "max_tokens": 120,
    }
    req = urllib.request.Request(
        f"{config.DEEPSEEK_BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config.DEEPSEEK_API_KEY}",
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
