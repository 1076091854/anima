"""记忆：写入、检索（关键词 × 重要性 × 时间衰减）。"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from . import db


def importance_of(text: str) -> float:
    score = 3.0
    for word, weight in (
        ("我", 1.0), ("喜欢", 1.5), ("讨厌", 1.5), ("怕", 1.5), ("想", 1.0),
        ("记得", 1.5), ("永远", 2.0), ("妈妈", 1.5), ("爸爸", 1.5), ("死", 2.0),
    ):
        if word in text:
            score += weight
    return min(10.0, score)


def add(con, text: str, importance: float = 5.0, kind: str = "episodic",
        valence: float = 0.0, arousal: float = 0.0, origin: str = "raw") -> None:
    con.execute(
        "INSERT INTO memories(ts, type, text, importance, valence, arousal, origin) VALUES(?,?,?,?,?,?,?)",
        (db.now(), kind, text, importance, valence, arousal, origin),
    )


def _bigrams(text: str) -> set[str]:
    s = "".join(ch for ch in text if not ch.isspace())
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _age_days(ts: str) -> float:
    try:
        t = datetime.fromisoformat(ts)
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - t).total_seconds() / 86400)
    except Exception:
        return 999.0


def retrieve(con, query: str, k: int = 3) -> list[dict]:
    rows = con.execute("SELECT * FROM memories ORDER BY id DESC LIMIT 200").fetchall()
    q = _bigrams(query)
    scored: list[tuple[float, dict]] = []

    for row in rows:
        m = _bigrams(row["text"])
        overlap = len(q & m) / max(1, len(q))
        recency = math.exp(-_age_days(row["ts"]) / 14.0)
        score = 2.0 * overlap + 0.4 * (row["importance"] / 10.0) + 0.6 * recency
        scored.append((score, dict(row)))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [m for s, m in scored[:k] if s > 0.2]


def recent(con, n: int = 5) -> list[dict]:
    rows = con.execute("SELECT * FROM memories ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    return [dict(r) for r in rows]
