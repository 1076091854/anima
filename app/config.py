"""配置与路径。所有相对路径都以项目根目录为基准。

模型接入是「可切换」的：
  - config/llm_providers.json 定义有哪些通道（base_url / model / key 环境变量）
  - data/settings.json 记录当前选中的通道（运行时切换，不入库）
  - 任何 OpenAI 兼容的中转站都可以加进来
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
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

PROVIDERS_PATH = ROOT / "config" / "llm_providers.json"
SETTINGS_PATH = ROOT / "data" / "settings.json"


@dataclass
class Provider:
    key: str
    name: str
    base_url: str
    model: str
    api_key: str
    protocol: str = "openai"
    min_gap: float = 5.5

    @property
    def online(self) -> bool:
        return bool(self.api_key and self.base_url and self.model)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def providers() -> dict[str, Provider]:
    data = _read_json(PROVIDERS_PATH, {})
    result: dict[str, Provider] = {}
    for key, item in (data.get("providers") or {}).items():
        env_prefix = key.upper().replace("-", "_")
        base_url = os.environ.get(f"{env_prefix}_BASE_URL") or item.get("base_url", "")
        model = os.environ.get(f"{env_prefix}_MODEL") or item.get("model", "")
        key_env = item.get("api_key_env", f"{env_prefix}_API_KEY")
        api_key = os.environ.get(key_env, "").strip()
        result[key] = Provider(
            key=key,
            name=item.get("name", key),
            base_url=base_url.rstrip("/"),
            model=model,
            api_key=api_key,
            protocol=(item.get("protocol") or "openai").lower(),
            min_gap=float(item.get("min_gap", 5.5)),
        )
    return result


def active_key() -> str:
    settings = _read_json(SETTINGS_PATH, {})
    configured = _read_json(PROVIDERS_PATH, {}).get("active", "")
    key = settings.get("provider") or configured
    return key if key in providers() else ""


def provider() -> Provider | None:
    items = providers()
    key = active_key()
    return items.get(key) if key else None


def online() -> bool:
    p = provider()
    return bool(p and p.online)


def set_active(key: str) -> None:
    if key not in providers():
        raise KeyError(key)
    settings = _read_json(SETTINGS_PATH, {})
    settings["provider"] = key
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def public_providers() -> list[dict]:
    current = active_key()
    return [
        {
            "key": p.key,
            "name": p.name,
            "base_url": p.base_url,
            "model": p.model,
            "online": p.online,
            "active": p.key == current,
        }
        for p in providers().values()
    ]
