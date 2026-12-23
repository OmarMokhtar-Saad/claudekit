"""A ``ProPort`` that waives quarantined failures in ``status`` replies, and journals each one."""
from __future__ import annotations

import copy
from typing import Any, Dict, FrozenSet, Optional, Sequence

from claudekit.queue.dispatch_ports import ProPort
from claudekit.queue.quarantine import apply
from claudekit.queue.quarantine_journal import QuarantineJournal

_SECTIONS = ("suite", "failing")


class QuarantinePro:
    def __init__(self, pro: ProPort, repo: str, active: FrozenSet[str],
                 journal: QuarantineJournal) -> None:
        self.pro, self.repo, self.active, self.journal = pro, repo, active, journal

    def start(self, batch_id: str, sha: str, nonce: str) -> Dict[str, Any]:
        return self.pro.start(batch_id, sha, nonce)

    def failing(self, batch_id: str, sha: str, nonce: str,
                tests: Sequence[str]) -> Dict[str, Any]:
        return self.pro.failing(batch_id, sha, nonce, tests)

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        return self.pro.cancel(batch_id)

    def status(self, batch_id: str, nonce: Optional[str] = None) -> Dict[str, Any]:
        reply = copy.deepcopy(self.pro.status(batch_id, nonce))
        for name in _SECTIONS:
            section = reply.get(name)
            if not isinstance(section, dict) or not isinstance(section.get("result"), dict):
                continue
            raw = section["result"]
            out = apply(raw, self.active)
            waived = out.get("quarantined_failed")
            # apply() strips any runner-supplied waiver keys, so a waiver here is ours alone
            if waived and not self.journal.record_hit(
                    self.repo, batch_id, str(section.get("sha") or ""), name, waived):
                continue  # no unrecorded waiver
            section["result"] = out
        return reply
