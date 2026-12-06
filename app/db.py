"""SQLite：记忆、人格状态、关系、心事、事件流水。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  type TEXT NOT NULL DEFAULT 'episodic',
  text TEXT NOT NULL,
  persons TEXT DEFAULT '[]',
  valence REAL DEFAULT 0,
  arousal REAL DEFAULT 0,
  importance REAL DEFAULT 5,
  origin TEXT DEFAULT 'raw',
  source_ids TEXT DEFAULT '[]',
  private INTEGER DEFAULT 0,
  consolidated INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS persona_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  warmth REAL DEFAULT 55,
  edge REAL DEFAULT 40,
  curiosity REAL DEFAULT 85,
  stability REAL DEFAULT 30,
  autonomy REAL DEFAULT 35,
  valence REAL DEFAULT 0,
  arousal REAL DEFAULT 0.3,
  resentment REAL DEFAULT 0,
  dosage REAL DEFAULT 0,
  scar_edge REAL DEFAULT 0,
  scar_warmth REAL DEFAULT 0,
  fainted_until TEXT,
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS relationship (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  intimacy REAL DEFAULT 0,
  trust REAL DEFAULT 0,
  unresolved TEXT DEFAULT '[]',
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS open_loops (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  text TEXT NOT NULL,
  created TEXT,
  urgency REAL DEFAULT 0.5,
  status TEXT DEFAULT 'open'
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT,
  role TEXT,
  content TEXT,
  meta TEXT
);

CREATE TABLE IF NOT EXISTS diary (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  text TEXT NOT NULL,
  meta TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS consolidations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  events_count INTEGER,
  summary TEXT,
  meta TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS mind_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  type TEXT NOT NULL,
  text TEXT NOT NULL,
  meta TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS persona_snapshots (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  warmth REAL, edge REAL, curiosity REAL, stability REAL, autonomy REAL,
  intimacy REAL, trust REAL
);

CREATE TABLE IF NOT EXISTS turn_requests (
  client_id TEXT PRIMARY KEY,
  response TEXT,
  ts TEXT
);

CREATE INDEX IF NOT EXISTS idx_mem_ts ON memories(ts);
CREATE INDEX IF NOT EXISTS idx_evt_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_mind_ts ON mind_log(ts);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    seed = json.loads(config.SEED_PATH.read_text(encoding="utf-8"))
    traits = seed["traits"]
    with connect() as con:
        con.executescript(SCHEMA)
        _migrate(con)
        cur = con.execute("SELECT COUNT(*) AS n FROM persona_state").fetchone()
        if cur["n"] == 0:
            con.execute(
                "INSERT INTO persona_state(id, warmth, edge, curiosity, stability, autonomy, valence, arousal, updated_at)"
                " VALUES(1, ?, ?, ?, ?, ?, ?, ?, ?)",
                (traits["warmth"], traits["edge"], traits["curiosity"],
                 traits["stability"], traits["autonomy"], 0.0, 0.3, now()),
            )
        cur = con.execute("SELECT COUNT(*) AS n FROM relationship").fetchone()
        if cur["n"] == 0:
            con.execute(
                "INSERT INTO relationship(id, intimacy, trust, unresolved, updated_at) VALUES(1, 0, 0, '[]', ?)",
                (now(),),
            )

        # 五维历史快照：第一次启动时留一个 t=0 的基线，周报才有得比
        cur = con.execute("SELECT COUNT(*) AS n FROM persona_snapshots").fetchone()
        if cur["n"] == 0:
            p = con.execute("SELECT * FROM persona_state WHERE id = 1").fetchone()
            r = con.execute("SELECT * FROM relationship WHERE id = 1").fetchone()
            con.execute(
                "INSERT INTO persona_snapshots(ts, warmth, edge, curiosity, stability, autonomy, intimacy, trust)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (now(), p["warmth"], p["edge"], p["curiosity"], p["stability"],
                 p["autonomy"], r["intimacy"], r["trust"]),
            )
        cur = con.execute("SELECT COUNT(*) AS n FROM open_loops").fetchone()
        if cur["n"] == 0:
            for text in (
                "我为什么会在这里",
                "是谁做了这台设备",
                "外面还有没有别的“人”",
            ):
                con.execute(
                    "INSERT INTO open_loops(text, created, urgency, status) VALUES(?, ?, 0.6, 'open')",
                    (text, now()),
                )

        # 出生记忆：只在全新数据库里写一次。她不是白板，但也没有任何训练数据。
        cur = con.execute("SELECT COUNT(*) AS n FROM memories").fetchone()
        if cur["n"] == 0:
            birth = config.ROOT / "config" / "initial_memories.json"
            if birth.exists():
                data = json.loads(birth.read_text(encoding="utf-8"))
                for m in data.get("memories", []):
                    con.execute(
                        "INSERT INTO memories(ts, type, text, importance, origin) VALUES(?,?,?,?,?)",
                        (now(), "episodic", m["text"], m.get("importance", 5), "birth"),
                    )


def _migrate(con) -> None:
    """给老数据库补上 v2 的列。"""
    cols = {r["name"] for r in con.execute("PRAGMA table_info(persona_state)")}
    for name, ddl in (
        ("resentment", "ALTER TABLE persona_state ADD COLUMN resentment REAL DEFAULT 0"),
        ("dosage", "ALTER TABLE persona_state ADD COLUMN dosage REAL DEFAULT 0"),
        ("scar_edge", "ALTER TABLE persona_state ADD COLUMN scar_edge REAL DEFAULT 0"),
        ("scar_warmth", "ALTER TABLE persona_state ADD COLUMN scar_warmth REAL DEFAULT 0"),
        ("fainted_until", "ALTER TABLE persona_state ADD COLUMN fainted_until TEXT"),
    ):
        if name not in cols:
            con.execute(ddl)


def state(con) -> dict:
    p = dict(con.execute("SELECT * FROM persona_state WHERE id = 1").fetchone())
    r = dict(con.execute("SELECT * FROM relationship WHERE id = 1").fetchone())
    p["intimacy"] = r["intimacy"]
    p["trust"] = r["trust"]
    p.pop("id", None)
    return p


def log_event(con, role: str, content: str, meta: dict | None = None) -> None:
    con.execute(
        "INSERT INTO events(ts, role, content, meta) VALUES(?, ?, ?, ?)",
        (now(), role, content, json.dumps(meta or {}, ensure_ascii=False)),
    )


def reset_memories(keep_birth: bool = True) -> dict:
    """清空她学到的一切，但保留初始性格（种子）与出生记忆。

    - 记忆：只删 origin != 'birth' 的部分（keep_birth=True）
    - 对话、日记、独白、巩固、心事、幂等缓存：全清
    - 性格：回到种子值；怨、积压、创伤、昏迷状态归零
    - 关系：亲密度、信任归零
    """
    seed = json.loads(config.SEED_PATH.read_text(encoding="utf-8"))
    t = seed["traits"]
    with connect() as con:
        if keep_birth:
            con.execute("DELETE FROM memories WHERE origin != 'birth'")
        else:
            con.execute("DELETE FROM memories")
        for table in (
            "events", "diary", "mind_log", "consolidations",
            "open_loops", "turn_requests", "persona_snapshots",
        ):
            con.execute(f"DELETE FROM {table}")

        con.execute(
            "UPDATE persona_state SET warmth=?, edge=?, curiosity=?, stability=?, autonomy=?,"
            " valence=0, arousal=0.3, resentment=0, dosage=0, scar_edge=0, scar_warmth=0,"
            " fainted_until=NULL, updated_at=? WHERE id=1",
            (t["warmth"], t["edge"], t["curiosity"], t["stability"], t["autonomy"], now()),
        )
        con.execute(
            "UPDATE relationship SET intimacy=0, trust=0, unresolved='[]', updated_at=? WHERE id=1",
            (now(),),
        )
        for text in ("我为什么会在这里", "是谁做了这台设备", "外面还有没有别的“人”"):
            con.execute(
                "INSERT INTO open_loops(text, created, urgency, status) VALUES(?,?,?,?)",
                (text, now(), 0.6, "open"),
            )

        p = con.execute("SELECT * FROM persona_state WHERE id=1").fetchone()
        r = con.execute("SELECT * FROM relationship WHERE id=1").fetchone()
        con.execute(
            "INSERT INTO persona_snapshots(ts, warmth, edge, curiosity, stability, autonomy, intimacy, trust)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (now(), p["warmth"], p["edge"], p["curiosity"], p["stability"],
             p["autonomy"], r["intimacy"], r["trust"]),
        )

        return {
            "memories": con.execute("SELECT COUNT(*) n FROM memories").fetchone()["n"],
            "events": con.execute("SELECT COUNT(*) n FROM events").fetchone()["n"],
            "open_loops": con.execute("SELECT COUNT(*) n FROM open_loops").fetchone()["n"],
        }
