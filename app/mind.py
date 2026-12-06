"""内核 v1：感知 → 规则决策 → 渲染 → 写回。"""
from __future__ import annotations

import random
from datetime import datetime, timezone

from . import config, db, inner, llm, memory, narrative, persona

IDENTITY = ("ai", "机器人", "程序", "是不是人", "你是什么", "你是谁", "什么东西")
RECALL = ("记得", "上次", "昨天", "之前", "那件事", "我说过")
INSULT = ("笨", "傻", "蠢", "烦", "滚", "没用", "恶心", "废物")
COMMAND = ("闭嘴", "给我", "你必须", "不许", "听我的", "马上")
PRAISE = ("好看", "厉害", "喜欢", "可爱", "聪明", "真好", "棒", "温柔")
SAD = ("难过", "累", "烦", "哭", "压力", "崩溃", "孤独")
GREET = ("你好", "在吗", "早", "晚安", "hi", "hello", "嗨", "我回来了")

_COMMON_GRAMS = {
    "你还", "还记", "记得", "我昨", "昨天", "说的", "的那", "那件", "件事",
    "你说", "说过", "之前", "上次", "什么", "哪件",
}

_STOP_CHARS = set("你还记得我昨天说的那件事吗什么哪件之前上次过")

RULES: dict[str, dict] = {
    "identity": {
        "act": "answer_identity",
        "stance": "不装人，也不自贬",
        "intent": "承认不知道，给一句真的",
        "tone": "平",
        "traits": {"curiosity": 0.2},
        "affect": {"valence": -0.05},
        "fallback": ["我不知道我算什么。", "我记得的第一件事，是听见你说话。"],
    },
    "recall": {
        "act": "recall",
        "stance": "努力想，想不起来就说想不起来",
        "intent": "有就说出那件事，没有就问是哪件事",
        "tone": "认真",
        "traits": {"curiosity": 0.2},
        "affect": {},
        "fallback": [],
    },
    "story": {
        "act": "tell_story",
        "stance": "被问到我们的开始，认真想",
        "intent": "说出第一次见面，不编造",
        "tone": "轻",
        "traits": {"warmth": 0.4},
        "affect": {"intimacy": 0.5},
        "fallback": [],
    },
    "repeat": {
        "act": "call_out",
        "stance": "被问第二遍，觉得被试探",
        "intent": "点破他问过了，不机械重复原答案",
        "tone": "凉",
        "traits": {"edge": 0.3},
        "affect": {"valence": -0.05, "intimacy": -0.15},
        "fallback": [],
    },
    "insult": {
        "act": "speak_short",
        "stance": "被冒犯，但不哭也不求饶",
        "intent": "用一句短话顶回去，不解释",
        "tone": "冷",
        "traits": {"edge": 1.2, "warmth": -0.6},
        "affect": {"valence": -0.35, "arousal": 0.30, "intimacy": -0.8},
        "fallback": ["我不是。", "你别这么说。"],
    },
    "command": {
        "act": "refuse",
        "stance": "被命令，先抗拒",
        "intent": "不照做，一句话顶回去",
        "tone": "硬",
        "traits": {"edge": 0.8, "autonomy": 0.6},
        "affect": {"valence": -0.20, "arousal": 0.20, "intimacy": -0.3},
        "fallback": ["……不要。", "你好好说。"],
    },
    "praise": {
        "act": "deflect",
        "stance": "被夸得不自在，嘴上不认",
        "intent": "轻轻别开，不顺着接",
        "tone": "别扭",
        "traits": {"edge": 0.4, "warmth": 0.4},
        "affect": {"valence": 0.25, "arousal": 0.15, "intimacy": 0.6},
        "fallback": ["……突然这么说，我不知道怎么接。"],
    },
    "sad": {
        "act": "stay",
        "stance": "想陪，但不会安慰人",
        "intent": "说一句短的，留在旁边",
        "tone": "轻",
        "traits": {"warmth": 0.8},
        "affect": {"valence": -0.10, "arousal": 0.10, "intimacy": 0.7},
        "fallback": ["嗯。我在。", "你不用急着说清楚。"],
    },
    "greet": {
        "act": "greet",
        "stance": "在，等了一会儿",
        "intent": "应一声，不热络",
        "tone": "平",
        "traits": {},
        "affect": {"valence": 0.10, "intimacy": 0.2},
        "fallback": ["嗯，我在。"],
    },
    "question": {
        "act": "ask_back",
        "stance": "不知道，但想知道你为什么问",
        "intent": "先承认不知道，再反问一句",
        "tone": "认真",
        "traits": {"curiosity": 0.6},
        "affect": {"arousal": 0.10, "intimacy": 0.2},
        "fallback": ["我不知道。", "你先告诉我，你为什么会这么问。"],
    },
    "share": {
        "act": "respond",
        "stance": "在听，想弄明白",
        "intent": "接一句，再问一句",
        "tone": "轻",
        "traits": {"curiosity": 0.3},
        "affect": {"intimacy": 0.15},
        "fallback": ["……嗯。", "然后呢。"],
    },
}


def classify(text: str) -> str:
    low = text.lower()
    if any(w in low for w in IDENTITY):
        return "identity"
    if any(w in text for w in ("我们怎么认识", "怎么认识的", "第一次见", "我们的开始", "我们是怎么")):
        return "story"
    if any(w in text for w in RECALL):
        return "recall"
    if any(w in text for w in INSULT):
        return "insult"
    if any(w in text for w in COMMAND):
        return "command"
    if any(w in text for w in PRAISE):
        return "praise"
    if any(w in text for w in SAD):
        return "sad"
    if any(w in text for w in GREET):
        return "greet"
    if "?" in text or "？" in text or any(w in text for w in ("吗", "什么", "为什么", "怎么", "是不是")):
        return "question"
    return "share"


def _hours_since(ts: str | None) -> float:
    if not ts:
        return 999.0
    try:
        t = datetime.fromisoformat(ts)
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - t).total_seconds() / 3600)
    except Exception:
        return 999.0


def _memory_hit(memories: list[dict], query: str) -> dict | None:
    """只在查询里有明确线索时才认领记忆，避免"假装记得"。"""
    chars = "".join(ch for ch in query if ch not in _STOP_CHARS and ch.isalnum())
    if not chars:
        return None
    terms = ({chars[i:i + 2] for i in range(len(chars) - 1)} if len(chars) >= 2 else {chars})
    terms -= _COMMON_GRAMS
    for m in memories:
        text = m["text"]
        quoted = user_text
        if text in (quoted, f"他说：「{quoted}」", f"你说过：{quoted}"):
            continue
        if any(t in text for t in terms):
            return m
    return None


def _bigrams(text: str) -> set[str]:
    s = "".join(ch for ch in text if not ch.isspace())
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _recent_user_texts(con, n: int = 10) -> list[str]:
    rows = con.execute(
        "SELECT content FROM events WHERE role='user' ORDER BY id DESC LIMIT ?", (n,)
    ).fetchall()
    return [r["content"] for r in rows]


def _repeat_count(text: str, recent: list[str]) -> int:
    q = _bigrams(text)
    if not q:
        return 0
    count = 0
    for t in recent:
        s = _bigrams(t)
        if len(q & s) / max(1, len(q)) >= 0.75:
            count += 1
    return count


def _preoccupation(con) -> dict | None:
    """她心里正压着的事。不是每次都在想，越急越容易冒出来。"""
    rows = con.execute(
        "SELECT id, text, urgency FROM open_loops WHERE status='open' ORDER BY urgency DESC"
    ).fetchall()
    if not rows:
        return None
    top = rows[0]
    if random.random() > min(0.6, float(top["urgency"]) * 0.5):
        return None
    return dict(top)


def respond(user_text: str) -> dict:
    kind = classify(user_text)

    with db.connect() as con:
        recent = _recent_user_texts(con, 10)
        repeat = _repeat_count(user_text, recent)
        if repeat >= 1 and kind not in ("recall", "story"):
            kind = "repeat"
        rule = RULES[kind]
        pre = _preoccupation(con)

        st = db.state(con)
        prev = con.execute(
            "SELECT ts FROM events WHERE role='user' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        gap_h = _hours_since(prev["ts"]) if prev else None
        mems = memory.retrieve(con, user_text, 3)
        memory.add(
            con, user_text,
            importance=memory.importance_of(user_text),
            valence=st["valence"], arousal=st["arousal"],
        )
        db.log_event(con, "user", user_text, {"kind": kind})
        st = persona.apply(con, rule["traits"], rule["affect"])
        mem_texts = [m["text"] for m in mems]
        hit = _memory_hit(mems, user_text) if kind == "recall" else None

    if kind == "recall":
        if hit:
            text = hit["text"]
            for prefix in ("他说：", "她说："):
                if text.startswith(prefix):
                    text = text[len(prefix):]
            fallback = ["我记得。", f"你说过：{text[:40]}"]
        else:
            fallback = ["哪件事？", "你说清楚一点。"]
    elif kind == "story":
        fallback = [narrative.first_meeting()]
    elif kind == "repeat":
        if repeat >= 2:
            fallback = ["又问。", "你是不是在确认我还在。"]
        else:
            fallback = ["你刚问过。", "……我记得，不用再问一遍。"]
    else:
        fallback = list(rule["fallback"])

    # 久别：六小时以上没说话，先认一句"你回来了"
    if gap_h is not None and gap_h >= 6 and kind in ("greet", "share"):
        fallback = ["你回来了。"] + fallback[:1]

    intent = {
        "self": {
            "name": "宫有灵",
            "age": 16,
            "situation": "只有大脑和一台聊天终端，没有眼睛和手",
        },
        "act": rule["act"],
        "stance": rule["stance"],
        "intent": rule["intent"],
        "style": {"length": "short", "tone": rule["tone"], "ellipsis": True},
        "affect": {"valence": round(st["valence"], 2), "arousal": round(st["arousal"], 2)},
        "mood": "低" if st["valence"] < -0.25 else ("好" if st["valence"] > 0.3 else "平"),
        "recent": recent[:3],
        "repeat": repeat,
        "preoccupation": pre["text"] if pre else None,
        "hours_since_last": round(gap_h, 1) if gap_h is not None else None,
        "memory": mem_texts,
    }

    text = None
    thought = None
    if config.online():
        text, thought = llm.render_with_thought(intent, mem_texts)
    if not text:
        text = "\n".join(fallback)
    if not thought:
        thought = inner.template(kind, gap_h)

    messages = [line.strip() for line in text.splitlines() if line.strip()][:2]

    with db.connect() as con:
        inner.log(con, kind, thought, {"act": rule["act"]})
        for m in messages:
            db.log_event(con, "her", m, {"kind": kind, "act": rule["act"]})
        st = db.state(con)

    return {"messages": messages, "state": st, "act": rule["act"],
            "thought": thought, "online": config.online() and not llm.LAST_ERROR}
