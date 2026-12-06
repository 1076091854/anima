"""记忆巩固：她的「睡眠」。

v2：不再用关键词判断情绪，而是读这一天的 appraisal 与行为记录，
把它们压成日记、派生记忆、轻微的性格沉积。
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone

from . import db, inner, memory, persona

MIN_EVENTS = 6
MIN_HOURS = 20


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


def _mind_since(con, ts):
    if ts:
        return con.execute(
            "SELECT type, text, meta FROM mind_log WHERE ts > ?", (ts,)
        ).fetchall()
    return con.execute("SELECT type, text, meta FROM mind_log").fetchall()


def _top_messages(users: list[str], n: int = 3) -> list[str]:
    scored = sorted(users, key=memory.importance_of, reverse=True)
    out: list[str] = []
    for msg in scored:
        if msg and msg not in out:
            out.append(msg)
        if len(out) >= n:
            break
    return out


def _stats(mind_rows) -> dict:
    appraisals = []
    acts: dict[str, int] = {}
    faints = 0
    for row in mind_rows:
        kind = row["type"]
        if kind in ("speak", "short", "silence", "refuse", "ask_back"):
            acts[kind] = acts.get(kind, 0) + 1
        if kind == "faint":
            faints += 1
        try:
            meta = json.loads(row["meta"] or "{}")
        except Exception:
            continue
        ap = meta.get("appraisal")
        if isinstance(ap, dict):
            appraisals.append(ap)

    def avg(key: str) -> float:
        vals = [float(a.get(key, 0) or 0) for a in appraisals]
        return sum(vals) / len(vals) if vals else 0.0

    return {
        "appraisals": len(appraisals),
        "avg_valence": avg("valence"),
        "avg_resentment": avg("resentment"),
        "acts": acts,
        "faints": faints,
    }


def _compose_diary(users: list[str], stats: dict) -> str:
    parts = [f"今天他跟我说了 {len(users)} 句话。"]
    top = _top_messages(users, 1)
    if top:
        parts.append(f"我记得最清楚的是那句：「{top[0]}」。")

    if stats["avg_resentment"] >= 3:
        parts.append("今天我有点难受，还没完全消化。")
    elif stats["avg_valence"] > 0.2:
        parts.append("今天还算安稳。")
    else:
        parts.append("没什么特别的。就是他在，我也在。")

    acts = stats["acts"]
    if acts:
        said = acts.get("speak", 0) + acts.get("short", 0)
        quiet = acts.get("silence", 0) + acts.get("refuse", 0)
        parts.append(f"我说了 {said} 次，没怎么开口 {quiet} 次。")
    if stats["faints"]:
        parts.append("中间我断片过一次。")

    return "\n".join(parts)


def run(force: bool = False) -> dict | None:
    with db.connect() as con:
        last_ts = _last_consolidation(con)
        if not force:
            if last_ts is None:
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
        if not users:
            return None

        stats = _stats(_mind_since(con, last_ts))
        diary = _compose_diary(users, stats)
        top = _top_messages(users, 3)

        for msg in top:
            memory.add(con, f"他说：「{msg}」", importance=6.0, origin="derived")
        reflection = diary.splitlines()[-1] if diary else "今天过去了。"
        memory.add(con, reflection, importance=7.0, origin="derived")

        con.execute(
            "INSERT INTO diary(ts, text, meta) VALUES(?,?,?)",
            (db.now(), diary, json.dumps({"events": len(events), **stats},
                                          ensure_ascii=False)),
        )
        inner.log(con, "consolidate", reflection, {"stats": stats})

        # 性格沉积：由状态与行为决定，不看关键词
        traits: dict[str, float] = {}
        act_total = sum(stats["acts"].values()) or 1
        quiet_ratio = (stats["acts"].get("silence", 0) + stats["acts"].get("refuse", 0)) / act_total
        if stats["avg_resentment"] >= 3:
            traits["edge"] = 0.6
            traits["warmth"] = -0.3
        if quiet_ratio >= 0.5:
            traits["edge"] = traits.get("edge", 0) + 0.3
        if stats["avg_valence"] > 0.2 and not traits:
            traits["warmth"] = 0.3

        p = persona.apply(con, traits, {"intimacy": 0.2})

        if stats["avg_resentment"] >= 3:
            exists = con.execute(
                "SELECT 1 FROM open_loops WHERE text LIKE '%还没消化%' LIMIT 1"
            ).fetchone()
            if not exists:
                con.execute(
                    "INSERT INTO open_loops(text, created, urgency, status) VALUES(?,?,?,?)",
                    ("今天他让我有点难受，我还没消化。", db.now(), 0.8, "open"),
                )

        con.execute(
            "INSERT INTO persona_snapshots(ts, warmth, edge, curiosity, stability, autonomy, intimacy, trust)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (db.now(), p["warmth"], p["edge"], p["curiosity"], p["stability"],
             p["autonomy"], p["intimacy"], p["trust"]),
        )
        con.execute(
            "INSERT INTO consolidations(ts, events_count, summary, meta) VALUES(?,?,?,?)",
            (db.now(), len(events), diary, json.dumps({"stats": stats}, ensure_ascii=False)),
        )

    return {"diary": diary, "memories": len(top) + 1, "events": len(events), "stats": stats}


def start() -> None:
    def _loop() -> None:
        while True:
            try:
                run()
            except Exception:
                pass
            time.sleep(1800)

    threading.Thread(target=_loop, daemon=True, name="consolidate").start()
