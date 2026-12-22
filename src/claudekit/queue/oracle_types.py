"""Oracle journal types: constants, run identities, result classification, entry (de)serialising."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List, Optional

from claudekit.queue import bisect_state

STATES = ("pending", "running", "yielding", "match", "mismatch", "unresolved")
MAX_TRIES = 3
MAX_FREE_LOSSES = 3
MAX_TIMEOUTS = 2
CI_RECHECK_S = 600
CI_WAIT_S = 21600
CANCEL_RETRY_S = 120
INFRA_EXITS = (124, 125, 126, 143)
INFRA_FLAGS = ("cancelled", "timed_out", "lost")
CI_VERDICTS = ("pending", "ok", "failed", "unknown")
DETERMINISTIC_ERRORS = ("bad_sha", "bad_nonce", "bad_batch_id", "bad_verb", "sha_mismatch")
NO_CHARGE_ERRORS = ("lock_guard_timeout", "lock_unreadable")


@dataclass
class MemberCi:
    pr: int
    head_sha: str
    verdict: str = "pending"
    failed: List[str] = field(default_factory=list)


@dataclass
class OracleEntry:
    parent_id: str
    staging_sha: str
    base_sha: str
    members: List[Dict[str, Any]]
    seed: str
    would_land_at: str
    state: str = "pending"
    attempts: int = 0
    run_ids: List[str] = field(default_factory=list)
    run_id: Optional[str] = None
    nonce: Optional[str] = None
    tries: List[str] = field(default_factory=list)
    yields: int = 0
    confirming: bool = False
    first_fail: Optional[Dict[str, Any]] = None
    flake: bool = False
    started_at: Optional[str] = None
    fresh_at: Optional[str] = None
    cancel_sent_at: Optional[str] = None
    decided_at: Optional[str] = None
    duration_s: Optional[float] = None
    exit: Optional[int] = None
    failed_tests: List[str] = field(default_factory=list)
    ci_verdict: str = "pending"
    ci_checked_at: Optional[str] = None
    ci_members: List[MemberCi] = field(default_factory=list)
    ci_not_counted: List[str] = field(default_factory=list)
    cleaned: bool = False
    stuck: int = 0
    free_losses: int = 0
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> "OracleEntry":
        if not isinstance(raw, dict):
            raise ValueError("entry is not an object")
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"unknown field {sorted(unknown)[0]}")
        data = dict(raw)
        for name, value in data.items():
            _check(name, value)
        data["ci_members"] = [_member(m) for m in data.get("ci_members", [])]
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError("missing field") from exc


def _member(raw: Any) -> MemberCi:
    if not isinstance(raw, dict) or set(raw) - {"pr", "head_sha", "verdict", "failed"}:
        raise ValueError("bad ci member")
    try:
        return MemberCi(**raw)
    except TypeError as exc:
        raise ValueError("bad ci member") from exc


_STR = ("parent_id", "staging_sha", "base_sha", "seed", "would_land_at", "state", "ci_verdict",
        "note")
_OPT_STR = ("run_id", "nonce", "started_at", "fresh_at", "cancel_sent_at", "decided_at",
            "ci_checked_at")
_INT = ("attempts", "yields", "stuck", "free_losses")
_OPT_INT = ("exit",)
_BOOL = ("confirming", "flake", "cleaned")
_LIST = ("members", "run_ids", "tries", "failed_tests", "ci_not_counted", "ci_members")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _type_ok(name: str, value: Any) -> bool:
    if name in _STR:
        return isinstance(value, str)
    if name in _OPT_STR:
        return value is None or isinstance(value, str)
    if name in _INT:
        return _is_int(value)
    if name in _OPT_INT:
        return value is None or _is_int(value)
    if name in _BOOL:
        return isinstance(value, bool)
    if name in _LIST:
        return isinstance(value, list)
    if name == "first_fail":
        return value is None or isinstance(value, dict)
    if name == "duration_s":
        return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool))
    return True


def _check(name: str, value: Any) -> None:
    if not _type_ok(name, value):
        raise ValueError(f"bad type for {name}")
    if name == "state" and value not in STATES:
        raise ValueError("bad state")
    if name == "ci_verdict" and value not in CI_VERDICTS:
        raise ValueError("bad ci_verdict")


def oracle_id(parent_id: str, attempt: int) -> str:
    """Oracle run id ``b-<parent date>-<6hex>``; label ``o`` cannot meet a probe label."""
    digest = hashlib.sha256(f"{parent_id}:o{attempt}".encode()).hexdigest()[:6]
    return f"b-{parent_id.split('-')[1]}-{digest}"


def run_nonce(seed: str, attempt: int) -> str:
    return bisect_state.derive(seed, f"oracle{attempt}")


def classify(result: Dict[str, Any]) -> str:
    """``match`` (exit 0), ``infra`` (cancelled, timed out, lost, infra exit) or ``fail``."""
    if any(result.get(flag) for flag in INFRA_FLAGS) or result.get("exit") in INFRA_EXITS:
        return "infra"
    return "match" if result.get("exit") == 0 else "fail"
