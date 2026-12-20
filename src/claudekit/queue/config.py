"""Queue role and directories. No host defaults: claudekit is public."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

ROLES = ("pro", "air")
DEFAULT_CONFIG = "~/.claude/queue/config.json"
_DIRS = (("state_dir", "state"), ("inbox_dir", "inbox"), ("mirror_dir", "mirror"))


class ConfigError(Exception):
    pass


@dataclass
class Config:
    role: str
    state_dir: Path
    inbox_dir: Path
    mirror_dir: Path
    air_host: Optional[str]
    trunk: Dict[str, str]

    def read_dir(self) -> Path:
        return self.mirror_dir if self.role == "pro" else self.state_dir


def _defaults() -> dict:
    base = Path(os.path.expanduser("~/.claude/queue"))
    return {key: base / sub for key, sub in _DIRS}


def _path(raw: dict, key: str, default: Path, where: Path) -> Path:
    value = raw.get(key)
    if value is None:
        return default
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{where}: {key} must be a non-empty string")
    return Path(os.path.expanduser(value))


def _read(path: Path) -> Optional[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path}: unreadable: {exc}") from exc
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path}: malformed JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: config must be a JSON object")
    return raw


def load(path: Optional[Path]) -> Config:
    where = Path(os.path.expanduser(DEFAULT_CONFIG)) if path is None else Path(path)
    raw = _read(where) or {}
    role = raw.get("role", "air")
    if role not in ROLES:
        raise ConfigError(f"{where}: role must be one of {ROLES}, got {role!r}")
    air_host = raw.get("air_host")
    if air_host is not None and not isinstance(air_host, str):
        raise ConfigError(f"{where}: air_host must be a string or null")
    trunk = raw.get("trunk", {})
    if not isinstance(trunk, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in trunk.items()
    ):
        raise ConfigError(f"{where}: trunk must map repo names to branch names")
    defaults = _defaults()
    dirs = {key: _path(raw, key, default, where) for key, default in defaults.items()}
    return Config(role=role, air_host=air_host, trunk=dict(trunk), **dirs)
