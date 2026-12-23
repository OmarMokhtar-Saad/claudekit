"""Dispatcher settings: the ``"dispatch"`` object of the queue config file, strictly validated."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from claudekit.queue import config as queue_config
from claudekit.queue import runner_args

HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,99}$")
SLOW_SUITE_S = 480
PRO_SUITE_TIMEOUT_S = 3750  # deployed Pro suite_timeout_s, TIMINGS.md
_KEYS = (
    "owner_login", "bot_login", "batch_cap", "batch_linger_s", "setup_s", "seed_suite_s", "heartbeat_s",
    "max_diff_lines", "max_diff_files", "pro_host", "pro_user", "pro_key", "bot_token_path",
    "board_out", "repos", "oracle", "land", "app_credentials_path", "github_owner_logins",
    "unreachable_cap_s", "canary_interval_s", "adaptive_window", "lookahead",
)
_REPO_KEYS = ("slug", "clone")
_SLUG = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


class DispatchConfigError(Exception):
    pass


@dataclass(frozen=True)
class RepoCfg:
    slug: str
    clone: Path
    canary_tests: Tuple[str, ...] = ()  # empty = outage breaker off
    required_checks: Tuple[str, ...] = ()  # empty = no look-ahead


@dataclass(frozen=True)
class DispatchConfig:
    owner_login: str
    state_dir: Path
    bot_login: str = ""
    batch_cap: int = 4
    lookahead: int = 1
    batch_linger_s: int = 0  # 0 = build as soon as one entry is ready
    setup_s: int = 0
    seed_suite_s: Optional[int] = None
    heartbeat_s: int = 600
    max_diff_lines: int = 2000
    max_diff_files: int = 200
    pro_host: Optional[str] = None
    pro_user: Optional[str] = None
    pro_key: Optional[Path] = None
    bot_token_path: Optional[Path] = None
    board_out: Optional[Path] = None
    repos: Mapping[str, RepoCfg] = field(default_factory=dict)
    oracle: int = 1
    land: int = 0
    app_credentials_path: Optional[Path] = None
    github_owner_logins: Tuple[str, ...] = ()  # empty = PR comment commands never read
    unreachable_cap_s: int = 600 + PRO_SUITE_TIMEOUT_S
    canary_interval_s: int = 900
    adaptive_window: int = 1

    def board_path(self) -> Path:
        return self.board_out or self.state_dir.parent / "board.html"


def effective_cap(cfg_cap: int, median_s: Optional[float]) -> int:
    """A slow suite forces one PR per batch."""
    if median_s is not None and median_s > SLOW_SUITE_S:
        return 1
    return cfg_cap


def _int(raw: Dict[str, Any], key: str, default: Optional[int], lo: int, hi: int) -> Optional[int]:
    value = raw.get(key, default)
    if value is None and default is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise DispatchConfigError(f"dispatch.{key} must be an integer in {lo}..{hi}")
    return value


def _text(raw: Dict[str, Any], key: str, required: bool = False) -> Optional[str]:
    value = raw.get(key)
    if value is None:
        if required:
            raise DispatchConfigError(f"dispatch.{key} is required")
        return None
    if not isinstance(value, str) or not value:
        raise DispatchConfigError(f"dispatch.{key} must be a non-empty string")
    return value


def _host(raw: Dict[str, Any], key: str) -> Optional[str]:
    value = _text(raw, key)
    if value is not None and not HOST_RE.match(value):
        raise DispatchConfigError(f"dispatch.{key} is not a valid host name")
    return value


def _abs(raw: Dict[str, Any], key: str) -> Optional[Path]:
    value = _text(raw, key)
    if value is None:
        return None
    if not Path(value).is_absolute():
        raise DispatchConfigError(f"dispatch.{key} must be an absolute path")
    return Path(value)


def _canary(name: str, item: Dict[str, Any]) -> Tuple[str, ...]:
    if "canary_tests" not in item:
        return ()
    ids = item["canary_tests"]
    if not (isinstance(ids, list) and 1 <= len(ids) <= 10
            and all(runner_args.is_test_id(i) for i in ids)):
        raise DispatchConfigError(f"dispatch.repos.{name}.canary_tests must be 1..10 test ids")
    return tuple(ids)


def _required(name: str, item: Dict[str, Any]) -> Tuple[str, ...]:
    if "required_checks" not in item:
        return ()
    names = item["required_checks"]
    if not (isinstance(names, list) and 1 <= len(names) <= 5 and all(
            isinstance(n, str) and 1 <= len(n) <= 80 and n.isprintable() for n in names)):
        raise DispatchConfigError(f"dispatch.repos.{name}.required_checks must be 1..5 names")
    return tuple(names)


def _repos(raw: Dict[str, Any]) -> Dict[str, RepoCfg]:
    value = raw.get("repos", {})
    if not isinstance(value, dict):
        raise DispatchConfigError("dispatch.repos must be an object")
    out: Dict[str, RepoCfg] = {}
    for name, item in value.items():
        if not isinstance(item, dict) or set(item) - {"canary_tests", "required_checks"} != set(_REPO_KEYS):
            raise DispatchConfigError(
                f"dispatch.repos.{name} needs slug and clone (optional: canary_tests, required_checks)")
        slug, clone = item["slug"], item["clone"]
        if not isinstance(slug, str) or not _SLUG.match(slug):
            raise DispatchConfigError(f"dispatch.repos.{name}.slug must be owner/name")
        if not isinstance(clone, str) or not Path(clone).is_absolute():
            raise DispatchConfigError(f"dispatch.repos.{name}.clone must be an absolute path")
        out[str(name)] = RepoCfg(slug, Path(clone), _canary(name, item),
                                _required(name, item))
    return out


_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


def _logins(raw: Dict[str, Any]) -> Tuple[str, ...]:
    value = raw.get("github_owner_logins", [])
    if not isinstance(value, list) or not all(
            isinstance(v, str) and _LOGIN.match(v) for v in value):
        raise DispatchConfigError("dispatch.github_owner_logins must be a list of GitHub logins")
    return tuple(value)


def _check_token_path(token: Optional[Path], state_dir: Path, key: str = "bot_token_path") -> None:
    if token is None:
        return
    base, real = state_dir.resolve(), token.resolve()
    if real == base or base in real.parents:
        raise DispatchConfigError(f"dispatch.{key} must not be inside the state dir")


def _check_land(land: int, creds: Optional[Path], oracle: int) -> None:
    if land != 1:
        return
    if creds is None:
        raise DispatchConfigError("dispatch.land needs dispatch.app_credentials_path")
    if oracle == 0:
        raise DispatchConfigError("dispatch.land needs dispatch.oracle 1 (the landing gate)")


def _cap(raw: Dict[str, Any], heartbeat: int) -> int:
    """How long a silent Pro is waited for; never shorter than the heartbeat."""
    default = heartbeat + PRO_SUITE_TIMEOUT_S
    cap = _int(raw, "unreachable_cap_s", default, 1, 604800) or default
    if cap < heartbeat:
        raise DispatchConfigError("dispatch.unreachable_cap_s must be at least heartbeat_s")
    return cap


def parse(raw: Any, state_dir: Path) -> DispatchConfig:
    if not isinstance(raw, dict):
        raise DispatchConfigError("dispatch must be an object")
    unknown = sorted(set(raw) - set(_KEYS))
    if unknown:
        raise DispatchConfigError(f"unknown dispatch key: {unknown[0]}")
    token = _abs(raw, "bot_token_path")
    _check_token_path(token, state_dir)
    creds = _abs(raw, "app_credentials_path")
    _check_token_path(creds, state_dir, "app_credentials_path")
    land = _int(raw, "land", 0, 0, 1) or 0
    oracle = _int(raw, "oracle", 1, 0, 1) or 0
    _check_land(land, creds, oracle)
    lookahead = _int(raw, "lookahead", 1, 0, 1) or 0
    heartbeat = _int(raw, "heartbeat_s", 600, 1, 86400) or 600
    return DispatchConfig(
        owner_login=_text(raw, "owner_login", required=True) or "",
        state_dir=state_dir,
        lookahead=lookahead,
        bot_login=_text(raw, "bot_login") or "",
        batch_cap=_int(raw, "batch_cap", 4, 1, 8) or 4,
        batch_linger_s=_int(raw, "batch_linger_s", 0, 0, 86400) or 0,
        setup_s=_int(raw, "setup_s", 0, 0, 86400) or 0,
        seed_suite_s=_int(raw, "seed_suite_s", None, 1, 86400),
        heartbeat_s=heartbeat, unreachable_cap_s=_cap(raw, heartbeat),
        max_diff_lines=_int(raw, "max_diff_lines", 2000, 1, 10_000_000) or 2000,
        max_diff_files=_int(raw, "max_diff_files", 200, 1, 2000) or 200,
        pro_host=_host(raw, "pro_host"), pro_user=_host(raw, "pro_user"),
        pro_key=_abs(raw, "pro_key"), bot_token_path=token,
        board_out=_abs(raw, "board_out"), repos=_repos(raw),
        oracle=oracle, land=land, app_credentials_path=creds,
        github_owner_logins=_logins(raw),
        canary_interval_s=_int(raw, "canary_interval_s", 900, 60, 86400) or 900,
        adaptive_window=_int(raw, "adaptive_window", 1, 0, 1) or 0,
    )


def load(path: Optional[Path]) -> DispatchConfig:
    """Read the queue config for directories and its ``dispatch`` object for the rest."""
    try:
        base = queue_config.load(path)
    except queue_config.ConfigError as exc:
        raise DispatchConfigError(str(exc)) from exc
    where = Path(path).expanduser() if path else Path(queue_config.DEFAULT_CONFIG).expanduser()
    try:
        data = json.loads(where.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DispatchConfigError(f"{where}: unreadable: {exc}") from exc
    return parse(data.get("dispatch", {}), base.state_dir)


def from_fixture(raw: Any, root: Path) -> DispatchConfig:
    """Dry-run settings from ``<root>/.facts.json`` (owner_login, optional batch_cap)."""
    if not isinstance(raw, dict):
        raise DispatchConfigError("fixture must be an object")
    settings = {k: raw[k] for k in ("owner_login", "batch_cap") if k in raw}
    return parse(settings, Path(root))
