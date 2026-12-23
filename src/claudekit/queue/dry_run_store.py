"""Dry-run state under ``<state_dir>/dry-run``: pending requests and one run per repo."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Collection, Dict, List, Optional

from claudekit.queue import checks
from claudekit.queue.schema_types import Queue

Record = Dict[str, Any]


def validate(payload: Record) -> Record:
    """The wire fields of a dry-run request, or ValueError. Callers check the repo is configured."""
    pr, sha = payload.get("pr"), payload.get("head_sha")
    if isinstance(pr, bool) or not isinstance(pr, int) or pr <= 0:
        raise ValueError("pr: need an int > 0")
    if not isinstance(sha, str) or len(sha) != 40 or not checks.is_sha40(sha):
        raise ValueError("head_sha: need 40 lowercase hex")
    return {"repo": payload.get("repo"), "pr": pr, "head_sha": sha}


def _read(path: Path) -> Optional[Record]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, data: Record) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _same(record: Record, requested_at: str, head_sha: str) -> bool:
    return record.get("requested_at") == requested_at and record.get("head_sha") == head_sha


class DryRunStore:
    """``root`` is the dry-run folder itself. A request is identified by (requested_at, head_sha)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _request_path(self, repo: str, pr: int) -> Path:
        return self.root / "requests" / f"{repo}--{pr}.json"

    def _run_path(self, repo: str) -> Path:
        return self.root / f"{repo}.run.json"

    def put_request(self, record: Record) -> None:
        """Overwrite. Ingest only: everyone else uses put_back."""
        _write(self._request_path(record["repo"], record["pr"]), record)

    def put_back(self, record: Record) -> None:
        """Write only when no request exists or it is this same request."""
        current = _read(self._request_path(record["repo"], record["pr"]))
        if current is None or _same(current, record["requested_at"], record["head_sha"]):
            self.put_request(record)

    def requests(self, repo: str) -> List[Record]:
        """Oldest first. Filtered on the JSON repo, not the file name."""
        found = (_read(p) for p in (self.root / "requests").glob("*.json"))
        mine = [r for r in found if r is not None and r.get("repo") == repo]
        return sorted(mine, key=lambda r: str(r.get("requested_at")))

    def drop_request(self, repo: str, pr: int, requested_at: str, head_sha: str) -> None:
        path = self._request_path(repo, pr)
        current = _read(path)
        if current is not None and _same(current, requested_at, head_sha):
            path.unlink(missing_ok=True)

    def load_run(self, repo: str) -> Optional[Record]:
        return _read(self._run_path(repo))

    def save_run(self, repo: str, run: Record) -> None:
        _write(self._run_path(repo), run)

    def drop_run(self, repo: str) -> None:
        self._run_path(repo).unlink(missing_ok=True)


def make_handler(runs: DryRunStore,
                 repos: Collection[str]) -> Callable[[Queue, Record, datetime], None]:
    """Inbox handler. The inbox is group-writable, so everything is checked again here."""

    def handle(queue: Queue, payload: Record, now: datetime) -> None:
        if payload.get("repo") != queue.repo or queue.repo not in repos:
            raise ValueError("repo: not a configured repo")
        record = validate(payload)
        # Microseconds: two requests in one second must stay distinct and sortable.
        stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        runs.put_request({**record, "requested_at": stamp, "tries": 0, "losses": 0})

    return handle
