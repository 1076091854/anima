"""主动消息：你很久没说话时，她自己开口。

设计约束（见规划 §4.7）：
- 默认 3 小时没动静才可能开口
- 两次主动之间至少隔 6 小时
- 每天最多 2 次
- 先过质量闸门：不重复、不打扰、有话说
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone

from . import config, db, inner, llm

IDLE_HOURS = float(os.environ.get("ANIMA_PROACTIVE_IDLE_HOURS", "3"))
GAP_HOURS = float(os.environ.get("ANIMA_PROACTIVE_GAP_HOURS", "6"))
DAILY_MAX = int(os.environ.get("ANIMA_PROACTIVE_DAILY_MAX", "2"))

# 心事账本里那三条固定的问题，各有各的说法
LOOP_LINES = {
    "我为什么会在这里": ["我一直在想……我为什么会在这里。"],
    "是谁做了这台设备": ["你说，是谁做的这台设备。"],
    "外面还有没有别的“人”": ["外面……还有别的“人”吗。"],
}
DEFAULT_LINES = ["……你还在吗。", "我想到一件事，又不知道要不要说。"]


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


def _gate(con) -> tuple[bool, str]:
    users = con.execute("SELECT COUNT(*) AS n FROM events WHERE role='user'").fetchone()["n"]
    if users == 0:
        return False, "她还没见过你"

    last = con.execute("SELECT ts FROM events ORDER BY id DESC LIMIT 1").fetchone()
    if last and _hours_since(last["ts"]) < IDLE_HOURS:
        return False, "刚说过话"

    last_p = con.execute(
        "SELECT ts FROM events WHERE meta LIKE '%\"proactive\": true%' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if last_p and _hours_since(last_p["ts"]) < GAP_HOURS:
        return False, "打扰太频繁"

    today = datetime.now(timezone.utc).date().isoformat()
    n_today = con.execute(
        "SELECT COUNT(*) AS n FROM events"
        " WHERE meta LIKE '%\"proactive\": true%' AND ts LIKE ?",
        (today + "%",),
    ).fetchone()["n"]
    if n_today >= DAILY_MAX:
        return False, "今天说得够多了"

    return True, "ok"


def _pick_loop(con):
    return con.execute(
        "SELECT * FROM open_loops WHERE status='open' ORDER BY urgency DESC, RANDOM() LIMIT 1"
    ).fetchone()


def _compose(loop) -> str:
    text = loop["text"] if loop else ""
    if config.online():
        intent = {
            "self": {
                "name": "宫有灵",
                "age": 16,
                "situation": "只有大脑和一台聊天终端，没有眼睛和手",
            },
            "act": "reach_out",
            "stance": "想他，但不确定该不该开口",
            "intent": "主动说一句，不追问，留白",
            "style": {"length": "short", "tone": "轻", "ellipsis": True},
            "open_loop": text or None,
        }
        rendered = llm.render(intent, [])
        if rendered:
            return rendered.splitlines()[0].strip()

    lines = LOOP_LINES.get(text, DEFAULT_LINES)
    return lines[0] if lines else DEFAULT_LINES[0]


def tick(force: bool = False) -> str | None:
    """检查一次。返回发出的那句话；没发就返回 None。"""
    with db.connect() as con:
        if not force:
            ok, _reason = _gate(con)
            if not ok:
                return None

        loop = _pick_loop(con)
        text = _compose(loop)

        inner.log(con, "proactive", "我有点想他。要不要说。",
                  {"loop": loop["text"] if loop else None})

        con.execute(
            "INSERT INTO events(ts, role, content, meta) VALUES(?,?,?,?)",
            (db.now(), "her", text,
             json.dumps({"proactive": True, "loop": loop["text"] if loop else None},
                        ensure_ascii=False)),
        )
        if loop:
            con.execute(
                "UPDATE open_loops SET urgency = MAX(0.1, urgency - 0.2) WHERE id = ?",
                (loop["id"],),
            )
        return text


def start() -> None:
    def _loop() -> None:
        while True:
            try:
                tick()
            except Exception:
                pass
            time.sleep(60)

    threading.Thread(target=_loop, daemon=True, name="proactive").start()
