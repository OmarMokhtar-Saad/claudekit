"""What the suite log says failed, and whether that list accounts for the whole red run."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from claudekit.queue import runner_args
from claudekit.queue.runner_passes import _SUMMARY, NO_TESTS, read_segment_tail

TAIL_BYTES = 2 * 1024 * 1024
MAX_FAILED = 200
_FAILED = re.compile(r"(?:FAILED|ERROR) (\S+)")

_HEADER = "short test summary info"
_FAILED_LINE = re.compile(r"^FAILED (\S+)(?: - .*)?$")
_BANNER = re.compile(r"^!{2,} .+ !{2,}$")
_XDIST_STOPS = ("maximum crashed workers reached", "node down:", "replacing crashed worker")
_FAILED_COUNT = re.compile(r"(\d+) failed")
_ERROR_COUNT = re.compile(r"(\d+) errors?")


def failed_tests(log_path: Path, offsets: Sequence[int] = ()) -> List[str]:
    """Failed ids from the log; with ``offsets`` each pass segment gets its own tail."""
    starts = list(offsets) or [0]
    ends: List[Optional[int]] = list(starts[1:]) + [None]
    found: Dict[str, None] = {}
    for start, end in zip(starts, ends):
        for line in read_segment_tail(log_path, start, end, TAIL_BYTES).splitlines():
            match = _FAILED.match(line)
            if match and runner_args.is_test_id(match.group(1)):
                found[match.group(1)] = None
    return list(found)[:MAX_FAILED]


def _whole_segment(log_path: Path, start: int, end: Optional[int]) -> Optional[str]:
    """The segment only if all of it fits the window ``failed_tests`` reads, else None."""
    try:
        size = os.stat(log_path).st_size if end is None else end
    except OSError:
        return None
    if size - start > TAIL_BYTES:
        return None
    return read_segment_tail(log_path, start, end, TAIL_BYTES) or None


def _red_segment_accounted(lines: Sequence[str]) -> bool:
    headers = [i for i, line in enumerate(lines) if _HEADER in line]
    if not headers:
        return False
    tail = lines[headers[-1] + 1:]
    if any("stopping after" in line or line.startswith("ERROR ") for line in tail):
        return False
    failed = 0
    for line in tail:
        if line.startswith("FAILED "):
            match = _FAILED_LINE.match(line)
            if not match or not runner_args.is_test_id(match.group(1)):
                return False
            failed += 1
    # a FAILED message may itself read like a summary ("... in 3s"): never take one
    summaries = [x for x in tail if not x.startswith("FAILED ") and _SUMMARY.search(x)]
    if not failed or not summaries or _ERROR_COUNT.search(summaries[-1]):
        return False
    counted = _FAILED_COUNT.search(summaries[-1])
    return counted is not None and int(counted.group(1)) == failed


def accounted(log_path: Path, offsets: Sequence[int], codes: Sequence[int]) -> bool:
    """True only when the listed FAILED ids are provably everything that made the suite red.

    ``codes`` are the raw per-pass pytest exits; their segments are the last ``len(codes)``
    offsets (earlier ones belong to the checks pre-pass). A segment too big to read whole,
    or one that cannot be read, is never accounted.
    """
    if not codes or len(offsets) < len(codes) or 1 not in codes:
        return False
    if any(code not in (0, 1, NO_TESTS) for code in codes):
        return False
    starts = list(offsets[-len(codes):])
    ends: List[Optional[int]] = [*starts[1:], None]
    for start, end, code in zip(starts, ends, codes):
        text = _whole_segment(log_path, start, end)
        if text is None:
            return False
        lines = text.splitlines()
        if any(_BANNER.match(line) for line in lines):
            return False
        if code == 1 and (any(mark in text for mark in _XDIST_STOPS)
                          or not _red_segment_accounted(lines)):
            return False
    return len(failed_tests(log_path, offsets)) < MAX_FAILED
