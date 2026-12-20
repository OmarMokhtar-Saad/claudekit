"""Runner log: JSON lines, every string cleaned, one rotation at 1 MB. Never raises."""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from claudekit.queue.checks import clean_text, iso_utc

MAX_BYTES = 1_000_000
LEVELS = ("info", "alert", "reject")


class RunnerLog:
    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self.path = path
        self.clock = clock

    def write(self, level: str, event: str, batch_id: Optional[str] = None, detail: str = "") -> None:
        """Best-effort: an unwritable log must never change a verb's outcome."""
        line = {"at": iso_utc(self.clock()), "level": level if level in LEVELS else "info",
                "event": clean_text(str(event), 60), "detail": clean_text(str(detail), 400)}
        if batch_id:
            line["batch_id"] = clean_text(str(batch_id), 40)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._rotate()
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, sort_keys=True, ensure_ascii=True) + "\n")
        except (OSError, ValueError):
            return

    def _rotate(self) -> None:
        try:
            if self.path.stat().st_size >= MAX_BYTES:
                os.replace(self.path, str(self.path) + ".1")
        except FileNotFoundError:
            return
