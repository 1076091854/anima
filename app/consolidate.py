"""记忆巩固：她的「睡眠」。

每 20 小时左右（或手动触发）做四件事：
  1. 收集上次巩固以来的对话
  2. 找出他说的最重要的话
  3. 写一篇日记 + 2–4 条派生记忆
  4. 让性格轻微沉积（可塑性低，所以变化很小）

没有这一步，「记忆改变性格」就只是设定。
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone

from . import db, inner, llm, memory, persona

MIN_EVENTS = 6
MIN_HOURS = 20

PRAISE = ("好看", "厉害", "喜欢", "可爱", "聪明", "真好", "棒", "温柔")
INSULT = ("笨", "傻", "蠢", "烦", "滚", "没用", "恶心", "废物")
SAD = ("难过", "累", "哭", "压力", "崩溃", "孤独")


def _hours_since(ts: str | None) -> float:
    if not ts:
        return 9999.0
    try:
        t = datetime.fromisoformat(ts)
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - t).total_seconds() / 3600)
    except Exception:
        return 9999.0


def _last_consolidation(con):
    row = con.execute("SELECT ts FROM consolidations ORDER BY id DESC LIMIT 1").fetchone()
    return row["ts"] if row else None


def _events_since(con, ts):
    if ts:
        return con.execute(
            "SELECT id, ts, role, content FROM events"
            " WHERE ts > ? AND role IN ('user','her') ORDER BY id",
            (ts,),
        ).fetchall()
    return con.execute(
        "SELECT id, ts, role, content FROM events WHERE role IN ('user','her') ORDER BY id"
    ).fetchall()


def _top_messages(users: list[str], n: int = 3) -> list[str]:
    scored = sorted(users, key=memory.importance_of, reverse=True)
    out: list[str] = []
    for msg in scored:
        if msg and msg not in out:
            out.append(msg)
        if len(out) >= n:
            break
    return out


def _compose_diary(users: list[str], hers: list[str]) -> str:
    joined = "".join(users)
    parts = [f"今天他跟我说了 {len(users)} 句话。"]

    top = _top_messages(users, 1)
    if top:
        parts.append(f"我记得最清楚的是那句：「{top[0]}」。")

    if any(w in joined for w in SAD):
        parts.append("他好像不太好。我不太会安慰，只能留在旁边。")
    elif any(w in joined for w in INSULT):
        parts.append("他今天说话有点冲。我没有走开，但记下了。")
    elif any(w in joined for w in PRAISE):
        parts.append("他夸我了。我不知道怎么接，但有点高兴。")
    else:
        parts.append("没什么特别的。就是他在，我也在。")

    if len(hers) >= 3:
        parts.append("我说的比平时多一点。")
    return "\n".join(parts)


def run(force: bool = False) -> dict | None:
    """执行一次巩固。不到时候返回 None。"""
    with db.connect() as con:
        last_ts = _last_consolidation(con)
        if not force:
            if last_ts is None:
                # 第一次：至少攒够一轮对话才值得巩固
                total = con.execute(
                    "SELECT COUNT(*) AS n FROM events WHERE role IN ('user','her')"
                ).fetchone()["n"]
                if total < MIN_EVENTS:
                    return None
            elif _hours_since(last_ts) < MIN_HOURS:
                return None

        events = _events_since(con, last_ts)
        if len(events) < MIN_EVENTS and not force:
            return None

        users = [e["content"] for e in events if e["role"] == "user"]
        hers = [e["content"] for e in events if e["role"] == "her"]
        if not users:
            return None

        diary = _compose_diary(users, hers)
        top = _top_messages(users, 3)

        # 派生记忆：他说的重点 + 一句反思
        for msg in top:
            memory.add(con, f"他说：「{msg}」", importance=6.0, origin="derived")
        reflection = diary.splitlines()[-1] if diary else "今天过去了。"
        memory.add(con, reflection, importance=7.0, origin="derived")

        # 日记
        con.execute(
            "INSERT INTO diary(ts, text, meta) VALUES(?,?,?)",
            (db.now(), diary, json.dumps({"events": len(events)}, ensure_ascii=False)),
        )
        inner.log(con, "consolidate",
                  diary.splitlines()[-1] if diary else "今天过去了。",
                  {"events": len(events)})

        # 性格轻微沉积
        joined = "".join(users)
        traits: dict[str, float] = {}
        affect: dict[str, float] = {"intimacy": 0.4}
        if any(w in joined for w in PRAISE):
            traits["warmth"] = 0.6
        if any(w in joined for w in INSULT):
            traits["edge"] = 0.4
            affect["valence"] = -0.1
        if any(w in joined for w in SAD):
            traits["warmth"] = traits.get("warmth", 0) + 0.4
        p = persona.apply(con, traits, affect)

        # 记一笔五维快照，周报靠它算变化
        con.execute(
            "INSERT INTO persona_snapshots(ts, warmth, edge, curiosity, stability, autonomy, intimacy, trust)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (db.now(), p["warmth"], p["edge"], p["curiosity"], p["stability"],
             p["autonomy"], p["intimacy"], p["trust"]),
        )

        # 新的心事
        if any(w in joined for w in SAD):
            exists = con.execute(
                "SELECT 1 FROM open_loops WHERE text LIKE '%他今天不太好%' LIMIT 1"
            ).fetchone()
            if not exists:
                con.execute(
                    "INSERT INTO open_loops(text, created, urgency, status) VALUES(?,?,?,?)",
                    ("他今天不太好，我想知道他后来怎么样了。", db.now(), 0.8, "open"),
                )

        con.execute(
            "INSERT INTO consolidations(ts, events_count, summary, meta) VALUES(?,?,?,?)",
            (db.now(), len(events), diary, json.dumps({"users": len(users), "hers": len(hers)},
                                                       ensure_ascii=False)),
        )

    return {"diary": diary, "memories": len(top) + 1, "events": len(events)}


def start() -> None:
    def _loop() -> None:
        while True:
            try:
                run()
            except Exception:
                pass
            time.sleep(1800)

    threading.Thread(target=_loop, daemon=True, name="consolidate").start()
