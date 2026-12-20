"""Bisect sidecar state: deterministic run identities and an atomic, validated JSON store."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence

from claudekit.queue import runner_args

MAX_FILE = 65536


def derive(secret: str, label: str) -> str:
    """32 hex chars, stable for (secret, label); valid as a runner nonce."""
    return hashlib.sha256(f"{secret}:{label}".encode()).hexdigest()[:32]


def probe_id(parent_id: str, k: int, build_try: int) -> str:
    """Probe batch id ``b-<date of parent>-<6hex>``; the date is taken from the parent id."""
    digest = hashlib.sha256(f"{parent_id}:p{k}t{build_try}".encode()).hexdigest()[:6]
    return f"b-{parent_id.split('-')[1]}-{digest}"


def fit_tests(tests: Sequence[str], head_len: int) -> List[str]:
    """Longest prefix of ``tests`` (<= MAX_TESTS) so head + space-joined ids fits MAX_RAW."""
    kept: List[str] = []
    total = head_len
    for test in tests:
        total += len(test) + (1 if kept else 0)
        if len(kept) >= runner_args.MAX_TESTS or total > runner_args.MAX_RAW:
            break
        kept.append(test)
    return kept


@dataclass
class BisectState:
    batch_id: str
    tests: List[str] = field(default_factory=list)
    phase: str = "rerun"
    step: int = 1
    reruns: List[int] = field(default_factory=list)
    started: bool = False
    build_try: int = 0
    probe_sha: Optional[str] = None
    fresh_at: Optional[str] = None


class StateStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, batch_id: str) -> Path:
        if not runner_args.is_batch_id(batch_id):
            raise ValueError("bad batch id")
        return self.root / f"{batch_id}.json"

    def load(self, batch_id: str) -> Optional[BisectState]:
        path = self._path(batch_id)
        try:
            if path.stat().st_size > MAX_FILE:
                return None
            state = BisectState(**json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return None
        return state if state.batch_id == batch_id else None

    def save(self, state: BisectState) -> None:
        path = self._path(state.batch_id)
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(state)), encoding="utf-8")
        os.replace(tmp, path)

    def delete(self, batch_id: str) -> None:
        try:
            self._path(batch_id).unlink()
        except FileNotFoundError:
            pass
