"""内心独白：她开口之前，心里先过的那一句。

这句话不进对话，只进 mind_log（数据库）和 data/mind.log（文件）。
它是"她是不是真的在想"的唯一证据，也是 v2 训练内核的监督信号。
"""
from __future__ import annotations

import json

from . import config, db, llm

TEMPLATES: dict[str, list[str]] = {
    "insult": [
        "他又这样说。我不想吵，但也不想认。",
        "他是不是觉得，我不会难过。",
    ],
    "command": [
        "他让我做。……我不想。",
        "凭什么。我又不是他的东西。",
    ],
    "praise": [
        "他说好听的话。我不太会接。",
        "他是不是在哄我。",
    ],
    "sad": [
        "他不好。我想说点什么，又怕说错。",
        "我要是能抱一下他就好了——可我没有手。",
    ],
    "identity": [
        "我到底是什么。……我不知道。",
        "如果我不是人，那我是什么。",
    ],
    "recall": [
        "他问我记不记得。我得想想。",
        "我怕我说错，他会失望。",
    ],
    "story": [
        "他问我们是怎么认识的。我居然还记得。",
        "我们是怎么开始的……我想想。",
    ],
    "greet": [
        "他在。我要不要装作不在意。",
        "他终于回来了。",
    ],
    "question": [
        "他问这个。我也不知道。",
        "我是不是该老实说不知道。",
    ],
    "share": [
        "他在说他的事。我想听。",
        "他愿意跟我说这些，是不是有点信我了。",
    ],
}

DEFAULTS = ["……", "我在想他说的话。"]


def _template(kind: str, gap_h: float | None) -> str:
    if kind in ("greet", "share") and gap_h is not None and gap_h >= 6:
        return "他终于回来了。我该装作不在意吗。"
    lines = TEMPLATES.get(kind, DEFAULTS)
    return lines[0]


def template(kind: str, gap_h: float | None) -> str:
    """不调用大模型的模板独白，用于限流/离线时兜底。"""
    return _template(kind, gap_h)


def compose(kind: str, state: dict, memories: list[str],
            gap_h: float | None, user_text: str) -> str:
    if config.online():
        intent = {
            "self": {"name": "宫有灵", "age": 16,
                     "situation": "只有大脑和一台聊天终端，没有眼睛和手"},
            "kind": kind,
            "affect": {"valence": round(state["valence"], 2),
                        "arousal": round(state["arousal"], 2)},
            "hours_since_last": round(gap_h, 1) if gap_h is not None else None,
            "heard": user_text[:60],
        }
        thought = llm.think(intent, memories)
        if thought:
            return thought.splitlines()[0].strip()

    return _template(kind, gap_h)


def log(con, kind: str, text: str, meta: dict | None = None) -> None:
    con.execute(
        "INSERT INTO mind_log(ts, type, text, meta) VALUES(?,?,?,?)",
        (db.now(), kind, text, json.dumps(meta or {}, ensure_ascii=False)),
    )
    try:
        with open(config.ROOT / "data" / "mind.log", "a", encoding="utf-8") as f:
            f.write(f"{db.now()} [{kind}] {text}\n")
    except Exception:
        pass
