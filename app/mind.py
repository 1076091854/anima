"""内核 v2：感知（appraisal）→ 动力学 → 行为策略 → 渲染。

没有关键词分类，没有行为脚本，没有模板回复。
大脑（大模型）不可用时，她会昏迷——因为她的意识就在那里。
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from . import config, continuity, db, inner, llm, memory, narrative, persona

FAINT_MINUTES = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        t = datetime.fromisoformat(ts)
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _recent_events(con, n: int = 12) -> list[dict]:
    rows = con.execute(
        "SELECT role, content FROM events WHERE role IN ('user','her')"
        " ORDER BY id DESC LIMIT ?",
        (n,),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


def _preoccupation(con) -> str | None:
    rows = con.execute(
        "SELECT text, urgency FROM open_loops WHERE status='open' ORDER BY urgency DESC"
    ).fetchall()
    if not rows:
        return None
    top = rows[0]
    if random.random() > min(0.6, float(top["urgency"]) * 0.5):
        return None
    return top["text"]


def _wondering(con) -> str | None:
    """她自己没弄明白、想问出口的一件事。"""
    row = con.execute(
        "SELECT text FROM open_loops WHERE status='open' ORDER BY RANDOM() LIMIT 1"
    ).fetchone()
    return row["text"] if row else None


def _faint(line: str) -> dict:
    until = (_now() + timedelta(minutes=FAINT_MINUTES)).isoformat(timespec="seconds")
    with db.connect() as con:
        con.execute(
            "UPDATE persona_state SET fainted_until=?, updated_at=? WHERE id=1",
            (until, db.now()),
        )
        db.log_event(con, "her", line, {"faint": True})
        inner.log(con, "faint", "大脑断了一下。", {})
        st = db.state(con)
    return {"messages": [line], "state": st, "fainted": True, "online": False}


def respond(user_text: str) -> dict:
    with db.connect() as con:
        st = db.state(con)
        until = _parse(st.get("fainted_until"))
        if until and until > _now():
            return {"messages": [], "state": st, "fainted": True, "online": False}

        just_woke = bool(until and until <= _now())
        if just_woke:
            con.execute("UPDATE persona_state SET fainted_until=NULL WHERE id=1")

        recent = _recent_events(con, 12)
        recent_lines = []
        for e in recent:
            line = ("他：" if e["role"] == "user" else "我：") + e["content"]
            if recent_lines and recent_lines[-1] == line:
                continue
            recent_lines.append(line)
        last_said = next((e["content"] for e in reversed(recent) if e["role"] == "her"), "")
        mems = memory.retrieve(con, user_text, 4)
        memory.add(con, user_text, importance=memory.importance_of(user_text))
        db.log_event(con, "user", user_text, {})
        mem_texts = [m["text"] for m in mems]
        topic = continuity.last_topic(con)
        recall = continuity.pick_recall(con, user_text, recent_lines + [user_text])
        long_recall = continuity.pick_long_recall(con, user_text, recent_lines + [user_text])

    appraisal = llm.appraise(user_text, recent_lines, st)
    if not appraisal:
        return _faint("头好晕……")

    with db.connect() as con:
        st = persona.apply_appraisal(con, appraisal)
        pre = _preoccupation(con)
        wondering = _wondering(con)

    stall = len(user_text.strip()) <= 8
    # 他情绪不好时，先接住他，不要拿自己的议程压过去
    valence = float(appraisal.get("valence", 0) or 0)
    agenda_ok = valence >= -0.2
    act = persona.choose_act(st, appraisal, stall=stall)
    intent = {
        "heard": user_text,
        "self": {"name": "宫有灵", "age": 16,
                 "situation": "只有大脑和一台聊天终端，没有眼睛和手"},
        "origin": narrative.first_meeting(),
        "drive": persona.seed().get("drive", ""),
        "act": act,
        "mood": "低" if st["valence"] < -0.25 else ("好" if st["valence"] > 0.3 else "平"),
        "state": {"resentment": round(st["resentment"], 1),
                  "valence": round(st["valence"], 2)},
        "recent": recent_lines[-12:],
        "topic": topic,
        "recall": recall,
        "long_recall": long_recall,
        "preoccupation": pre,
        "wondering": wondering if agenda_ok else None,
        "stall": stall,
        "last_said": last_said,
        "appraisal": appraisal,
        "just_woke": just_woke,
    }

    rendered = llm.render_act(intent, mem_texts)
    if not rendered:
        return _faint("我的脑袋好乱……")

    say = (rendered.get("say") or "").strip()
    thought = (rendered.get("thought") or "").strip()
    if not say:
        say = "……" if act == "silence" else "嗯。"

    messages = [line.strip() for line in say.splitlines() if line.strip()][:2]

    with db.connect() as con:
        con.execute("UPDATE persona_state SET fainted_until=NULL WHERE id=1")
        inner.log(con, act, thought or "……", {"appraisal": appraisal})
        for m in messages:
            db.log_event(con, "her", m, {"act": act})
        st = db.state(con)

    return {
        "messages": messages,
        "state": st,
        "act": act,
        "thought": thought,
        "appraisal": appraisal,
        "topic": topic,
        "recall": recall,
        "long_recall": long_recall,
        "fainted": False,
        "online": True,
    }
