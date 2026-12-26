"""把数据库里的历史导出成可读的 Markdown。

用法（在项目根目录）：
    python scripts/export_history.py

输出：
    docs/history/<日期范围>_对话.md / 记忆.md / 独白.md / 日记.md
    docs/history/<今天>_状态与成长.md
    docs/history/重置前/<备份名>_*.md
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TZ = ZoneInfo("Asia/Shanghai")


def local(ts: str | None):
    if not ts:
        return None
    try:
        t = datetime.fromisoformat(ts)
        if t.tzinfo is None:
            t = t.replace(tzinfo=ZoneInfo("UTC"))
        return t.astimezone(TZ)
    except Exception:
        return None


def rowdict(r) -> dict:
    return {k: r[k] for k in r.keys()}


def export_db(db_path: Path, prefix: str, target: Path, title: str) -> dict:
    target.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    tables = {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    events = [rowdict(r) for r in con.execute("SELECT id, ts, role, content FROM events ORDER BY id")] if "events" in tables else []
    memories = [rowdict(r) for r in con.execute("SELECT id, ts, type, text, importance, origin FROM memories ORDER BY id")] if "memories" in tables else []
    mind = [rowdict(r) for r in con.execute("SELECT id, ts, type, text, meta FROM mind_log ORDER BY id")] if "mind_log" in tables else []
    diary = [rowdict(r) for r in con.execute("SELECT id, ts, text FROM diary ORDER BY id")] if "diary" in tables else []

    lines = [f"# {title}", "", f"> 导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M')} ｜ 来源：`{db_path}`", ""]
    by_day: dict[str, list] = {}
    for e in events:
        t = local(e["ts"])
        key = t.strftime("%Y-%m-%d") if t else "未知日期"
        by_day.setdefault(key, []).append((t, e))
    for day in sorted(by_day):
        lines += [f"## {day}", ""]
        for t, e in by_day[day]:
            who = "他" if e["role"] == "user" else "她"
            hhmm = t.strftime("%H:%M") if t else ""
            lines += [f"**{hhmm} · {who}**", ""]
            for para in (e["content"] or "").splitlines() or [""]:
                lines.append(f"> {para}")
            lines.append("")
    (target / f"{prefix}对话.md").write_text("\n".join(lines), encoding="utf-8")

    lines = [f"# {title} · 记忆", ""]
    for m in memories:
        t = local(m["ts"])
        when = t.strftime("%Y-%m-%d %H:%M") if t else ""
        lines.append(f"- {when} ｜ `{m['type']}` ｜ 重要性 {m['importance']} ｜ {m['origin']} ｜ {m['text']}")
    (target / f"{prefix}记忆.md").write_text("\n".join(lines), encoding="utf-8")

    lines = [f"# {title} · 独白", ""]
    for m in mind:
        t = local(m["ts"])
        when = t.strftime("%Y-%m-%d %H:%M") if t else ""
        ap = ""
        try:
            meta = json.loads(m["meta"] or "{}")
            if meta.get("appraisal"):
                ap = f" ｜ 评估 {json.dumps(meta['appraisal'], ensure_ascii=False)}"
        except Exception:
            pass
        lines.append(f"- {when} ｜ `{m['type']}` ｜ {m['text']}{ap}")
    (target / f"{prefix}独白.md").write_text("\n".join(lines), encoding="utf-8")

    lines = [f"# {title} · 日记", ""]
    for d in diary:
        t = local(d["ts"])
        lines += [f"## {t.strftime('%Y-%m-%d %H:%M') if t else ''}", "", d["text"], ""]
    (target / f"{prefix}日记.md").write_text("\n".join(lines), encoding="utf-8")

    con.close()
    return {"events": len(events), "memories": len(memories), "mind": len(mind), "diary": len(diary)}


def main() -> None:
    from app import db

    out = ROOT / "docs" / "history"
    out.mkdir(parents=True, exist_ok=True)

    summary = export_db(ROOT / "data" / "anima.db", "2026-12-06_至_2026-12-26_", out,
                        "有灵 · 20 天对话史（2026-12-06 → 2026-12-26）")

    with db.connect() as con:
        snaps = [rowdict(r) for r in con.execute("SELECT * FROM persona_snapshots ORDER BY id")]
        st = db.state(con)
        loops = [rowdict(r) for r in con.execute("SELECT text, urgency, status FROM open_loops ORDER BY id")]

    lines = ["# 有灵 · 状态与成长", "", "## 人格快照", "",
             "| 时间 | 温度 | 锋利 | 好奇 | 稳度 | 自守 | 亲近 | 信任 |",
             "|---|---|---|---|---|---|---|---|"]
    for s in snaps:
        t = local(s["ts"])
        lines.append(
            f"| {t.strftime('%m-%d %H:%M') if t else ''} | {s['warmth']:.1f} | {s['edge']:.1f} | "
            f"{s['curiosity']:.1f} | {s['stability']:.1f} | {s['autonomy']:.1f} | "
            f"{s['intimacy']:.1f} | {s['trust']:.1f} |"
        )
    keys = ("warmth", "edge", "curiosity", "stability", "autonomy", "valence", "arousal",
            "resentment", "dosage", "scar_edge", "scar_warmth", "intimacy", "trust")
    lines += ["", "## 当前状态", "", "```json",
              json.dumps({k: st[k] for k in keys}, ensure_ascii=False, indent=2), "```", "",
              "## 未完成的心事", ""]
    for loop in loops:
        lines.append(f"- （紧迫度 {loop['urgency']}，{loop['status']}）{loop['text']}")
    (out / "2026-12-26_状态与成长.md").write_text("\n".join(lines), encoding="utf-8")

    for b in sorted((ROOT / "data" / "backups").glob("*.db")):
        s = export_db(b, b.stem + "_", out / "重置前", "有灵 · 重置前历史（" + b.stem + "）")
        print(b.name, s)

    print("live:", summary)


if __name__ == "__main__":
    main()
