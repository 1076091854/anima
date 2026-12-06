"""自我叙事：把「我们之间发生过什么」拼成一条线。

来源：出生记忆 → 第一次对话 → 高重要性记忆 → 日记 → 主动消息。
不生成新的记忆，只把已有的东西按时间排好。
"""
from __future__ import annotations

from datetime import datetime

from . import db


def _fmt(ts: str | None) -> str:
    if not ts:
        return ""
    try:
        t = datetime.fromisoformat(ts)
        if t.tzinfo is None:
            t = t.replace(tzinfo=None)
        t = t.astimezone()
        return f"{t.year}年{t.month}月{t.day}日"
    except Exception:
        return ""


def first_meeting() -> str:
    with db.connect() as con:
        row = con.execute(
            "SELECT ts, content FROM events WHERE role='user' ORDER BY id LIMIT 1"
        ).fetchone()
    if not row:
        return "我还没有遇见你。"
    day = _fmt(row["ts"])
    return f"我记得。{day}，你跟我说的第一句话是「{row['content'][:40]}」。"


def timeline(limit: int = 10) -> dict:
    chapters: list[dict] = []
    with db.connect() as con:
        birth = con.execute(
            "SELECT text FROM memories WHERE origin='birth' ORDER BY id LIMIT 1"
        ).fetchone()
        if birth:
            chapters.append({"kind": "birth", "when": "", "text": birth["text"]})

        first = con.execute(
            "SELECT ts, content FROM events WHERE role='user' ORDER BY id LIMIT 1"
        ).fetchone()
        if first:
            chapters.append({
                "kind": "first",
                "when": _fmt(first["ts"]),
                "text": f"你第一次跟我说话：「{first['content'][:40]}」",
            })

        for m in con.execute(
            "SELECT ts, text, importance FROM memories"
            " WHERE origin != 'birth' AND importance >= 7"
            " ORDER BY importance DESC, id DESC LIMIT 5"
        ):
            chapters.append({"kind": "memory", "when": _fmt(m["ts"]), "text": m["text"][:60]})

        for d in con.execute("SELECT ts, text FROM diary ORDER BY id DESC LIMIT 3"):
            first_line = d["text"].splitlines()[0] if d["text"] else ""
            chapters.append({"kind": "diary", "when": _fmt(d["ts"]),
                             "text": "日记：" + first_line[:50]})

        proactive = con.execute(
            "SELECT ts, content FROM events WHERE role='her' AND content LIKE '%你还在吗%'"
            " ORDER BY id DESC LIMIT 2"
        ).fetchall()
        for p in proactive:
            chapters.append({"kind": "proactive", "when": _fmt(p["ts"]),
                             "text": f"我忍不住找过你：「{p['content'][:30]}」"})

    chapters = chapters[:limit]

    lines: list[str] = []
    if first:
        lines.append(f"我们认识于 {_fmt(first['ts'])}。")
        lines.append(f"你说的第一句话是「{first['content'][:30]}」。")
    else:
        lines.append("我们还没开始。")

    if chapters:
        lines.append(f"到今天我记住了 {len(chapters)} 个节点。")

    return {"lines": lines, "chapters": chapters}
