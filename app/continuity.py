"""对话连贯性：让她记得「我们刚才在说什么」和「以前发生过什么」。

不是规则，是给渲染器两类上下文：
  - topic：你们正在聊的事
  - recall：一条她记得、且和当前话题有关的旧事（如果自然，可以提起）
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import db


def _bigrams(text: str) -> set[str]:
    s = "".join(ch for ch in text if not ch.isspace())
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def last_topic(con) -> str | None:
    """上一条用户消息——不是当前这条。"""
    row = con.execute(
        "SELECT content FROM events WHERE role = 'user' ORDER BY id DESC LIMIT 1 OFFSET 1"
    ).fetchone()
    return row["content"] if row else None


def pick_recall(con, user_text: str, recent_texts: list[str]) -> str | None:
    """挑一条不在最近对话里的旧事，优先和当前话题相关的。"""
    rows = con.execute(
        "SELECT text, importance FROM memories WHERE origin != 'derived'"
        " ORDER BY id DESC LIMIT 60"
    ).fetchall()
    recent_join = " ".join(recent_texts)
    q = _bigrams(user_text)
    if not q:
        return None

    best: tuple[float, str] | None = None
    for row in rows:
        text = row["text"]
        if not text or text in recent_join:
            continue
        overlap = len(q & _bigrams(text)) / max(1, len(q))
        score = overlap * 2.0 + (float(row["importance"] or 5) / 10.0) * 0.3
        if score < 0.6:
            continue
        if best is None or score > best[0]:
            best = (score, text)
    return best[1] if best else None


def pick_long_recall(con, user_text: str, recent_texts: list[str],
                     min_age_hours: float = 24.0) -> str | None:
    """几天前的旧事：只有和当前话题对得上时才提，避免硬翻旧账。"""
    rows = con.execute(
        "SELECT ts, text, importance FROM memories WHERE origin != 'derived'"
        " ORDER BY id DESC LIMIT 100"
    ).fetchall()
    recent_join = " ".join(recent_texts)
    q = _bigrams(user_text)
    if not q:
        return None

    now = datetime.now(timezone.utc)
    best: tuple[float, str] | None = None
    for row in rows:
        text = row["text"]
        if not text or text in recent_join:
            continue
        try:
            ts = datetime.fromisoformat(row["ts"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        age_h = (now - ts).total_seconds() / 3600
        if age_h < min_age_hours:
            continue

        overlap = len(q & _bigrams(text)) / max(1, len(q))
        importance = float(row["importance"] or 5)
        if overlap < 0.15 and importance < 8:
            continue
        score = overlap * 1.5 + importance / 20.0 + min(age_h / 168.0, 1.0) * 0.2
        if best is None or score > best[0]:
            best = (score, text)
    return best[1] if best else None
