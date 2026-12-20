"""CI cross-check: per-commit verdict from check-runs and commit statuses (``gh api``)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from claudekit.queue import runner_args
from claudekit.queue.dispatch_config import _SLUG
from claudekit.queue.dispatch_ports import ForgeError, RunEnv
from claudekit.queue.forge_gh import TIMEOUT_S, decode_pages

_FAILED_CONCLUSIONS = ("failure", "timed_out", "action_required", "startup_failure")
_NOT_COUNTED = ("skipped", "neutral", "stale")
_FORBIDDEN = ("403", "404", "Resource not accessible")


@dataclass(frozen=True)
class CiFacts:
    verdict: str  # pending | ok | failed | unknown
    failed: Tuple[str, ...] = ()
    not_counted: Tuple[str, ...] = ()


def _latest(items: Sequence[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    """Latest item per name: highest ``id`` wins, later position breaks a tie."""
    best: Dict[str, Tuple[int, int, Dict[str, Any]]] = {}
    for pos, item in enumerate(items):
        name = str(item.get(key, ""))
        rank = (int(item.get("id", 0) or 0), pos)
        if name not in best or rank >= best[name][:2]:
            best[name] = (rank[0], rank[1], item)
    return [v[2] for v in best.values()]


def _check_kind(run: Dict[str, Any]) -> str:
    if run.get("status") != "completed":
        return "pending"
    conclusion = run.get("conclusion")
    if conclusion == "success":
        return "success"
    if conclusion in _FAILED_CONCLUSIONS:
        return "failed"
    if conclusion in _NOT_COUNTED:
        return "not_counted"
    return "cancelled"


def _status_kind(status: Dict[str, Any]) -> str:
    state = status.get("state")
    if state == "success":
        return "success"
    if state in ("failure", "error"):
        return "failed"
    return "pending"


def summarize(check_runs: Sequence[Dict[str, Any]], statuses: Sequence[Dict[str, Any]]) -> CiFacts:
    """Pure verdict: cancelled and skipped never count as green; no data is ``unknown``."""
    kinds: List[Tuple[str, str]] = [(_check_kind(r), str(r.get("name", "")))
                                    for r in _latest(check_runs, "name")]
    kinds += [(_status_kind(s), str(s.get("context", ""))) for s in _latest(statuses, "context")]
    failed = tuple(n for k, n in kinds if k == "failed")
    not_counted = tuple(n for k, n in kinds if k == "not_counted")
    present = {k for k, _ in kinds}
    if failed:
        verdict = "failed"
    elif "pending" in present:
        verdict = "pending"
    elif "cancelled" in present or "success" not in present:
        verdict = "unknown"
    else:
        verdict = "ok"
    return CiFacts(verdict, failed, not_counted)


class GhCi:
    def __init__(self, run: RunEnv, env: Mapping[str, str]) -> None:
        self._run = run
        self._env = env

    def _api(self, path: str, paginate: bool) -> str:
        argv = ["gh", "api", *(["--paginate"] if paginate else []), path]
        res = self._run(argv, None, TIMEOUT_S, self._env, None)
        if res.returncode != 0:
            text = f"{res.stdout} {res.stderr}"
            raise ForgeError("ci_forbidden" if any(m in text for m in _FORBIDDEN) else "gh_failed")
        return res.stdout

    def member_ci(self, slug: str, sha: str) -> CiFacts:
        if not isinstance(slug, str) or not _SLUG.match(slug) or not runner_args.is_sha(sha):
            raise ForgeError("bad_args")
        runs: List[Dict[str, Any]] = []
        for page in decode_pages(self._api(f"repos/{slug}/commits/{sha}/check-runs?filter=latest",
                                           True)):
            if not isinstance(page, dict) or not isinstance(page.get("check_runs"), list):
                raise ForgeError("bad_json")
            runs += [r for r in page["check_runs"] if isinstance(r, dict)]
        try:
            body = json.loads(self._api(f"repos/{slug}/commits/{sha}/status", False))
        except ValueError as exc:
            raise ForgeError("bad_json") from exc
        if not isinstance(body, dict) or not isinstance(body.get("statuses"), list):
            raise ForgeError("bad_json")
        return summarize(runs, [s for s in body["statuses"] if isinstance(s, dict)])
