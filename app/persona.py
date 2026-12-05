"""人格状态：读种子、按证据更新、护栏。"""
from __future__ import annotations

import json

from . import config, db

TRAITS = ("warmth", "edge", "curiosity", "stability", "autonomy")


def seed() -> dict:
    return json.loads(config.SEED_PATH.read_text(encoding="utf-8"))


def plasticity() -> dict:
    return seed()["plasticity"]


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def apply(con, traits_delta: dict, affect_delta: dict | None = None) -> dict:
    """单次事件的增量会乘以该维度的可塑性（0.10–0.25），所以性格变化很慢。"""
    p = db.state(con)
    pl = plasticity()

    for k, v in (traits_delta or {}).items():
        if k in TRAITS:
            p[k] = _clamp(p[k] + v * pl.get(k, 0.15), 0.0, 100.0)

    for k, v in (affect_delta or {}).items():
        if k == "valence":
            p["valence"] = _clamp(p["valence"] + v, -1.0, 1.0)
        elif k == "arousal":
            p["arousal"] = _clamp(p["arousal"] + v, 0.0, 1.0)
        elif k == "intimacy":
            p["intimacy"] = _clamp(p["intimacy"] + v, 0.0, 100.0)
        elif k == "trust":
            p["trust"] = _clamp(p["trust"] + v, 0.0, 100.0)

    con.execute(
        "UPDATE persona_state SET warmth=?, edge=?, curiosity=?, stability=?, autonomy=?, valence=?, arousal=?, updated_at=? WHERE id=1",
        (p["warmth"], p["edge"], p["curiosity"], p["stability"], p["autonomy"],
         p["valence"], p["arousal"], db.now()),
    )
    con.execute(
        "UPDATE relationship SET intimacy=?, trust=?, updated_at=? WHERE id=1",
        (p["intimacy"], p["trust"], db.now()),
    )
    return p
