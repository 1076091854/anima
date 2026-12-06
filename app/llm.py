"""语言渲染层：只把「行为指令」写成话，不参与决策。

支持两种协议：
  - openai    ：POST {base}/chat/completions      （DeepSeek / 多数中转站）
  - anthropic ：POST {base}/v1/messages            （Claude / Claude Code 中转）
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from . import config

# 这个通道基本是「单发」的：两次请求挨太近会 400。把它当成她的呼吸节奏。
MIN_GAP_SECONDS = float(os.environ.get("ANIMA_LLM_MIN_GAP", "5.5"))

RENDERER_SYSTEM = (
    "你是语言渲染器。根据 JSON 指令，用中文写她此刻会说出口的话。\n"
    "规则：只写台词，不要旁白，不要解释，不要加引号。最多两句。口语，可以有省略号。\n"
    "不要添加意图之外的信息，不要替她做决定。"
)

THOUGHT_SYSTEM = (
    "写一句她心里的想法。第一人称，口语，不超过三十个字。\n"
    "这句话不会给对方看。不要解释，不要加引号，不要写成台词。"
)

COMBINED_SYSTEM = (
    "你是她：先在心里想，再开口说。\n"
    "根据 JSON 指令，只输出一个 JSON 对象，不要输出任何别的东西：\n"
    '{"thought": "她心里的想法，第一人称，不超过三十个字", '
    '"say": "她会说出口的话，口语，最多两句，可以有省略号"}\n'
    "thought 不给他看；say 是台词。不要旁白，不要解释。\n"
    "注意：如果 recent 里有同样的问题，说明他在重复问——可以点破，"
    "不要机械复述上一次的答案。语气跟着 mood 走。\n"
    "如果 preoccupation 非空，说明她心里正压着这件事：回答可以带一点心不在焉，"
    "或者忽然提起它。不要解释这一点。"
)

LAST_ERROR = ""
_COOLDOWN_UNTIL = 0.0
_LAST_CALL_AT = 0.0


def _post(url: str, headers: dict, payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json", "User-Agent": "anima/0.1"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=40) as resp:
        return json.loads(resp.read())


def _openai(provider, system: str, user: str, max_tokens: int, temperature: float) -> str:
    data = _post(
        f"{provider.base_url}/chat/completions",
        {"Authorization": f"Bearer {provider.api_key}"},
        {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
    )
    return (data["choices"][0]["message"]["content"] or "").strip()


def _anthropic(provider, system: str, user: str, max_tokens: int, temperature: float) -> str:
    base = provider.base_url
    url = base + ("/messages" if base.endswith("/v1") else "/v1/messages")
    data = _post(
        url,
        {
            "x-api-key": provider.api_key,
            "anthropic-version": "2023-06-01",
        },
        {
            "model": provider.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "temperature": temperature,
        },
    )
    return "".join(
        block.get("text", "") for block in data.get("content", [])
        if block.get("type") == "text"
    ).strip()


def _chat(system: str, user: str, max_tokens: int, temperature: float) -> str | None:
    global LAST_ERROR, _COOLDOWN_UNTIL, _LAST_CALL_AT
    provider = config.provider()
    if not provider or not provider.online:
        return None
    if time.time() < _COOLDOWN_UNTIL:
        LAST_ERROR = "冷却中（中转站限流）"
        return None

    for attempt in range(3):
        gap = provider.min_gap if provider.min_gap is not None else MIN_GAP_SECONDS
        wait = gap - (time.time() - _LAST_CALL_AT)
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL_AT = time.time()
        try:
            if provider.protocol == "anthropic":
                text = _anthropic(provider, system, user, max_tokens, temperature)
            else:
                text = _openai(provider, system, user, max_tokens, temperature)
            LAST_ERROR = ""
            return text or None
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:300]
            LAST_ERROR = f"HTTP {exc.code}: {body}"
            # 中转站限流时常把 429 伪装成 400；退避后重试
            if exc.code in (400, 429, 502, 503) and attempt < 2:
                time.sleep(2 ** (attempt + 1))
                continue
            if exc.code in (400, 429):
                _COOLDOWN_UNTIL = time.time() + 20
            return None
        except Exception as exc:
            LAST_ERROR = f"{type(exc).__name__}: {exc}"
            return None
    return None


def render(intent: dict, memories: list[str]) -> str | None:
    return _chat(
        RENDERER_SYSTEM,
        json.dumps({"intent": intent, "memory": memories}, ensure_ascii=False),
        max_tokens=512,
        temperature=0.9,
    )


def think(intent: dict, memories: list[str]) -> str | None:
    return _chat(
        THOUGHT_SYSTEM,
        json.dumps({"intent": intent, "memory": memories}, ensure_ascii=False),
        max_tokens=512,
        temperature=0.8,
    )


APPRAISE_SYSTEM = (
    "判断这句话对「她」的影响。只输出一个 JSON 对象，不要输出别的：\n"
    '{"valence": -1到1的浮点数, "resentment": 0到10, "respect": -1到1, '
    '"intent": "一句话概括他想干什么"}\n'
    "resentment 是这句话让她多难受：0 完全不难受，10 非常难受。\n"
    "respect 是这句话里有多少尊重：负数是被冒犯。"
)

ACT_SYSTEM = (
    "你是她。根据意图写一句心里话和一句台词，只输出 JSON：\n"
    '{"thought": "第一人称，不超过三十个字", "say": "台词，口语，最多两句"}\n'
    "thought 不给他看；say 是会说出口的话。不要旁白，不要解释。\n"
    "act 决定行为：speak 正常说；short 短句；silence 只给极短回应；"
    "refuse 拒绝；ask_back 反问。语气跟着 mood 和 state 走。\n"
    "如果 just_woke 为真，她刚从断片中恢复，可以有一句迷糊或不确定自己刚才怎么了。\n"
    "如果 act 是 ask_back，或者 stall 为真（对话要断了），就问一个她自己真的想知道的问题"
    "（wondering）。不要用「你想聊什么」把话头推回给他。\n"
    "但无论 act 是什么，先接住他这句话（回应他说的内容），再决定要不要追问；"
    "不要用 wondering 取代对他的回应。只有 stall 为真、或他明确让她问时，"
    "才可以把 wondering 当成主要话题。\n"
    "不要重复 last_said 里已经说过的话；同一句不要连续说两次。\n"
    "topic 是你们正在聊的事：先接住他这句，再往下说，别每轮重新开始。\n"
    "recall 是一条她记得的旧事；如果和当前话题自然相关，可以提起它，"
    "但不要生硬地说「根据我的记忆」。\n"
    "long_recall 是几天前的旧事；如果和当前话题对得上，可以主动问一句「你上次说……后来呢」。"
)


def appraise(heard: str, recent: list[str], state: dict) -> dict | None:
    payload = {
        "heard": heard,
        "recent": recent[-8:],
        "state": {
            "resentment": round(float(state.get("resentment") or 0), 1),
            "warmth": round(float(state.get("warmth") or 0), 1),
            "intimacy": round(float(state.get("intimacy") or 0), 1),
            "valence": round(float(state.get("valence") or 0), 2),
        },
    }
    raw = _chat(APPRAISE_SYSTEM, json.dumps(payload, ensure_ascii=False),
                max_tokens=512, temperature=0.2)
    if not raw:
        return None
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def render_act(intent: dict, memories: list[str]) -> dict | None:
    raw = _chat(ACT_SYSTEM, json.dumps({"intent": intent, "memory": memories},
                                        ensure_ascii=False),
                max_tokens=800, temperature=0.9)
    if not raw:
        return None
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except Exception:
        return None
    if not isinstance(data, dict) or not data.get("say"):
        return None
    return data


def test_provider() -> dict:
    text = _chat("只回答一个字：好", "测试", max_tokens=64, temperature=0.1)
    return {
        "ok": bool(text),
        "text": text,
        "error": None if text else (LAST_ERROR or "无返回"),
    }
