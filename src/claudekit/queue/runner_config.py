"""Pro runner config: one repo per runner, no host defaults (claudekit is public)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

DEFAULT_CONFIG = "~/.claude/queue-runner/config.json"
DEFAULT_ROOT = "~/.claude/queue-runner"
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")
_REMOTE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,49}")
_INT_RANGES = {
    "suite_timeout_s": (60, 14400),
    "fetch_timeout_s": (5, 3600),
    "worktree_timeout_s": (5, 3600),
    "lease_s": (10, 3600),
    "renew_s": (1, 600),
    "stale_grace_s": (0, 3600),
    "reap_after_s": (60, 31536000),
    "suite_workers": (0, 32),
}
_STR_KEYS = ("repo_dir", "repo_name", "remote", "worktree_parent", "root", "python")
_KNOWN = frozenset(_STR_KEYS) | frozenset(_INT_RANGES) | {"suite_paths", "docs_only_readers", "docs_only_trunk",
                                                          "checks_script", "retry_failed_once",
                                                          "slot_dir"}


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class RunnerConfig:
    repo_dir: Path
    repo_name: str
    remote: str
    worktree_parent: Path
    root: Path
    python: str
    suite_paths: Tuple[str, ...]
    suite_timeout_s: int
    fetch_timeout_s: int
    worktree_timeout_s: int
    lease_s: int
    renew_s: int
    stale_grace_s: int
    reap_after_s: int
    suite_workers: int
    docs_only_readers: bool = False
    docs_only_trunk: str = "main"
    checks_script: str = ""  # scripts/ path of the CI checks pre-pass; "" = off
    retry_failed_once: bool = True
    slot_dir: str = ""  # folder of slot-* files; "" = off

    @property
    def lock_path(self) -> Path:
        return self.root / "suite.lock"

    @property
    def log_path(self) -> Path:
        return self.root / "runner.log"

    def run_dir(self, batch_id: str) -> Path:
        return self.root / "runs" / batch_id

    @property
    def worktree_prefix(self) -> str:
        return f"{self.repo_name}-wt-batch-"

    def worktree(self, batch_id: str) -> Path:
        return self.worktree_parent / f"{self.worktree_prefix}{batch_id}"


def _read(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"runner config unreadable: {type(exc).__name__}") from None
    if not isinstance(data, dict):
        raise ConfigError("runner config must be a JSON object")
    unknown = sorted(set(data) - _KNOWN)
    if unknown:
        raise ConfigError(f"runner config: unknown key(s) {', '.join(unknown)[:100]}")
    return data


def _text(data: Dict[str, Any], key: str, default: Optional[str]) -> str:
    value = data.get(key, default)
    if not isinstance(value, str) or not value:
        raise ConfigError(f"runner config: {key} must be a non-empty string")
    return value


def _ints(data: Dict[str, Any], defaults: Dict[str, int]) -> Dict[str, int]:
    out = {}
    for key, (low, high) in _INT_RANGES.items():
        value = data.get(key, defaults[key])
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ConfigError(f"runner config: {key} must be an integer {low}..{high}")
        out[key] = value
    return out


def _suite_paths(data: Dict[str, Any]) -> Tuple[str, ...]:
    value = data.get("suite_paths", ["tests/"])
    ok = isinstance(value, list) and value and all(
        isinstance(p, str) and re.fullmatch(r"tests/[A-Za-z0-9_/.-]*", p) and ".." not in p
        for p in value
    )
    if not ok:
        raise ConfigError("runner config: suite_paths must be a list of tests/ paths")
    return tuple(value)


def _flag(data: Dict[str, Any], key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"runner config: {key} must be true or false")
    return value


def _checks_script(data: Dict[str, Any]) -> str:
    value = data.get("checks_script", "")
    ok = value == "" or (isinstance(value, str) and ".." not in value
                         and re.fullmatch(r"scripts/[A-Za-z0-9_.-]+\.py", value))
    if not ok:
        raise ConfigError("runner config: checks_script must be empty or a scripts/ path")
    return value


def _abs(text: str, key: str) -> Path:
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise ConfigError(f"runner config: {key} must be an absolute path")
    return path


def _slot_dir(data: Dict[str, Any]) -> str:
    if data.get("slot_dir", "") == "":
        return ""
    return str(_abs(_text(data, "slot_dir", None), "slot_dir"))


def load(path: Optional[Path]) -> RunnerConfig:
    data = _read((path or Path(DEFAULT_CONFIG)).expanduser())
    if "repo_dir" not in data:
        raise ConfigError("runner config: repo_dir is required")
    repo_dir = _abs(_text(data, "repo_dir", None), "repo_dir")
    name = _text(data, "repo_name", repo_dir.name)
    if name in (".", "..") or _REPO.fullmatch(name) is None:
        raise ConfigError("runner config: repo_name has unsafe characters")
    remote = _text(data, "remote", "origin")
    if _REMOTE.fullmatch(remote) is None:
        raise ConfigError("runner config: remote has unsafe characters")
    trunk = _text(data, "docs_only_trunk", "main")
    if _REMOTE.fullmatch(trunk) is None:
        raise ConfigError("runner config: docs_only_trunk has unsafe characters")
    defaults = dict(suite_timeout_s=1800, fetch_timeout_s=180, worktree_timeout_s=120,
                    lease_s=120, renew_s=30, stale_grace_s=60, reap_after_s=86400,
                    suite_workers=0)
    return RunnerConfig(
        repo_dir=repo_dir, repo_name=name, remote=remote,
        worktree_parent=_abs(_text(data, "worktree_parent", "~/IdeaProjects"), "worktree_parent"),
        root=_abs(_text(data, "root", DEFAULT_ROOT), "root"),
        python=_text(data, "python", "python3"),
        suite_paths=_suite_paths(data),
        docs_only_readers=_flag(data, "docs_only_readers", False),
        docs_only_trunk=trunk,
        checks_script=_checks_script(data),
        retry_failed_once=_flag(data, "retry_failed_once", True),
        slot_dir=_slot_dir(data),
        **_ints(data, defaults),
    )
