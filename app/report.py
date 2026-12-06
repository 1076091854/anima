"""性格周报：把「她变了」变成能读的几行。

数据来源：
  - persona_snapshots：五维的历史快照
  - diary：她写过的日记
  - mind_log：她的独白类型统计
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db

TRAITS = [
    ("warmth", "温度"),
    ("edge", "锋利"),
    ("curiosity", "好奇"),
    ("stability", "稳度"),
    ("autonomy", "自守"),
]


def _parse(ts: str) -> datetime:
    t = datetime.fromisoformat(ts)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t


def weekly(days: int = 7) -> dict:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)

    with db.connect() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM persona_snapshots ORDER BY id")]
        diary = [dict(r) for r in con.execute(
            "SELECT ts, text FROM diary ORDER BY id DESC LIMIT 7")]
        counts = {
            r["type"]: r["n"]
            for r in con.execute(
                "SELECT type, COUNT(*) AS n FROM mind_log WHERE ts >= ? GROUP BY type",
                (cutoff.isoformat(timespec="seconds"),),
            )
        }
        loops = con.execute(
            "SELECT COUNT(*) AS n FROM open_loops WHERE status = 'open'"
        ).fetchone()["n"]

    if not rows:
        return {"lines": ["还没有足够的历史。"], "changes": [], "days": days,
                "diary": [], "open_loops": loops}

    baseline = rows[0]
    for r in rows:
        if _parse(r["ts"]) <= cutoff:
            baseline = r
    latest = rows[-1]

    changes = []
    for key, label in TRAITS:
        delta = latest[key] - baseline[key]
        if abs(delta) >= 0.3:
            changes.append({"trait": label, "delta": round(delta, 1)})

    intimacy_delta = latest["intimacy"] - baseline["intimacy"]

    lines: list[str] = []
    if changes:
        lines.append("这周她变了：" + "，".join(
            f"{c['trait']} {c['delta']:+.1f}" for c in changes) + "。")
    else:
        lines.append("这周她几乎没变。")

    if abs(intimacy_delta) >= 0.5:
        lines.append(f"亲近 {'+' if intimacy_delta > 0 else ''}{intimacy_delta:.1f}。")
    if counts.get("insult"):
        lines.append(f"你顶撞过她 {counts['insult']} 次。")
    if counts.get("praise"):
        lines.append(f"你夸过她 {counts['praise']} 次。")
    if counts.get("sad"):
        lines.append(f"你难过的时候，她陪了 {counts['sad']} 次。")
    if diary:
        lines.append(f"她写了 {len(diary)} 篇日记。")

    return {
        "lines": lines,
        "changes": changes,
        "days": days,
        "baseline": baseline["ts"],
        "latest": latest["ts"],
        "diary": [{"ts": d["ts"], "text": d["text"].splitlines()[0]} for d in diary[:3]],
        "open_loops": loops,
    }
