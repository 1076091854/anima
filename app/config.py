"""配置与路径。所有相对路径都以项目根目录为基准。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env(ROOT / ".env")

SEED_PATH = ROOT / "config" / "persona_seed.json"
CHARTER_PATH = ROOT / "config" / "persona_charter.md"
DB_PATH = Path(os.environ.get("ANIMA_DB", str(ROOT / "data" / "anima.db")))
WEB_DIR = ROOT / "mobile" / "www"

DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

ONLINE = bool(DEEPSEEK_API_KEY)
