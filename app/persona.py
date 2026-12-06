"""人格状态：情绪动力学。

不是「关键词 → 反应」，是：
  负面情绪累积 → 随时间衰减 → 越过耐受线后累积剂量 → 剂量越阈值 → 性格永久偏移
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone

from . import config, db

TRAITS = ("warmth", "edge", "curiosity", "stability", "autonomy")

TAU_HOURS = 8.0          # 负面情绪半衰期约 5.5 小时
TOLERATE = 60.0          # 超过这条线才开始「伤到」
DOSAGE_THRESHOLD = 200.0 # 累积剂量越过它，性格永久偏移一次


def seed() -> dict:
    return json.loads(config.SEED_PATH.read_text(encoding="utf-8"))


def plasticity() -> dict:
    return seed()["plasticity"]


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _hours_since(ts: str | None) -> float:
    if not ts:
        return 0.0
    try:
        t = datetime.fromisoformat(ts)
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - t).total_seconds() / 3600)
    except Exception:
        return 0.0


def tick(st: dict) -> tuple[float, float, float, float]:
    """时间流逝：R 衰减、D 累积、越阈值则永久偏移。"""
    r = float(st.get("resentment") or 0)
    d = float(st.get("dosage") or 0)
    scar_e = float(st.get("scar_edge") or 0)
    scar_w = float(st.get("scar_warmth") or 0)

    dt = _hours_since(st.get("updated_at"))
    if dt > 0:
        r *= math.exp(-dt / TAU_HOURS)
        d += max(0.0, r - TOLERATE) * dt

    if d >= DOSAGE_THRESHOLD:
        pl = plasticity()
        scar_e += 1.5 * pl.get("edge", 0.15)
        scar_w += 1.0 * pl.get("warmth", 0.15)
        d = 0.0

    return r, d, scar_e, scar_w


def apply_appraisal(con, appraisal: dict) -> dict:
    """把「他这句话让我多难受」写进状态。"""
    st = db.state(con)
    r, d, scar_e, scar_w = tick(st)

    dr = _clamp(float(appraisal.get("resentment", 0) or 0), -10.0, 10.0)
    dv = _clamp(float(appraisal.get("valence", 0) or 0), -1.0, 1.0)
    respect = _clamp(float(appraisal.get("respect", 0) or 0), -1.0, 1.0)

    r = _clamp(r + dr, 0.0, 100.0)
    valence = _clamp(st["valence"] + dv, -1.0, 1.0)
    # 被冒犯时，亲近感也会退一点；被尊重时缓慢靠近
    intimacy = _clamp(st["intimacy"] + (0.3 if respect > 0.3 else (-0.2 if respect < -0.3 else 0.05)), 0.0, 100.0)

    con.execute(
        "UPDATE persona_state SET resentment=?, dosage=?, scar_edge=?, scar_warmth=?,"
        " valence=?, updated_at=? WHERE id=1",
        (r, d, scar_e, scar_w, valence, db.now()),
    )
    con.execute(
        "UPDATE relationship SET intimacy=?, updated_at=? WHERE id=1",
        (intimacy, db.now()),
    )
    return db.state(con)


def effective(st: dict) -> dict:
    """永久创伤的表达被正向性格「冲淡」：伤还在，但没那么外露。"""
    mit = min(0.8, (st["warmth"] + st["trust"]) / 200.0)
    return {
        "edge": max(0.0, st["edge"] + st["scar_edge"] * (1.0 - mit)),
        "warmth": max(0.0, st["warmth"] - st["scar_warmth"] * (1.0 - mit)),
    }


def apply(con, traits_delta: dict, affect_delta: dict | None = None) -> dict:
    """兼容旧接口：巩固时用来做一次轻微的性格沉积。"""
    st = db.state(con)
    pl = plasticity()
    p = dict(st)
    for k, v in (traits_delta or {}).items():
        if k in TRAITS:
            p[k] = _clamp(p[k] + v * pl.get(k, 0.15), 0.0, 100.0)
    for k, v in (affect_delta or {}).items():
        if k == "valence":
            p["valence"] = _clamp(p["valence"] + v, -1.0, 1.0)
        elif k == "intimacy":
            p["intimacy"] = _clamp(p["intimacy"] + v, 0.0, 100.0)
        elif k == "trust":
            p["trust"] = _clamp(p["trust"] + v, 0.0, 100.0)
    con.execute(
        "UPDATE persona_state SET warmth=?, edge=?, curiosity=?, stability=?, autonomy=?,"
        " valence=?, updated_at=? WHERE id=1",
        (p["warmth"], p["edge"], p["curiosity"], p["stability"], p["autonomy"],
         p["valence"], db.now()),
    )
    con.execute(
        "UPDATE relationship SET intimacy=?, trust=?, updated_at=? WHERE id=1",
        (p["intimacy"], p["trust"], db.now()),
    )
    return db.state(con)


def choose_act(st: dict, appraisal: dict, stall: bool = False) -> str:
    """行为不是查表，是由状态决定的概率分布里抽一个。"""
    eff = effective(st)
    r = st["resentment"]
    respect = float(appraisal.get("respect", 0) or 0)
    high = max(0.0, r - 70.0)  # 越过 70 之后加速恶化

    # 好奇：这是她的内驱力，不该只在面板上是个数字
    curious = max(0.0, float(st.get("curiosity") or 0) - 40.0) * 0.012
    stall_bonus = 0.8 if stall else 0.0

    logits = {
        "speak": 1.2 + eff["warmth"] * 0.010 + st["intimacy"] * 0.006 - r * 0.025,
        "short": 0.3 + r * 0.028 + st["arousal"] * 0.6,
        "silence": -0.6 + r * 0.030 + high * 0.060 + (1.0 - st["intimacy"] / 100.0) * 0.5,
        "refuse": -1.0 + eff["edge"] * 0.010 + r * 0.035 + high * 0.040 - respect * 0.8,
        "ask_back": 0.2 + st["curiosity"] * 0.008 - r * 0.012 + curious + stall_bonus,
    }
    # softmax（温度 0.9）
    m = max(logits.values())
    exp = {k: math.exp((v - m) / 0.9) for k, v in logits.items()}
    total = sum(exp.values())
    rnd = __import__("random").random() * total
    acc = 0.0
    for k, v in exp.items():
        acc += v
        if rnd <= acc:
            return k
    return "speak"
