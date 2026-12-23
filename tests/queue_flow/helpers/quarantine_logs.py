"""Suite logs for the quarantine accounting tests: real pytest runs, hand segments, mutants."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import textwrap
import types
from pathlib import Path
from typing import Any, Dict, NamedTuple, Optional, Sequence, Tuple

from claudekit.queue import runner_report
from claudekit.queue.runner_passes import _SUMMARY, build_passes

FAIL_ID = "tests/test_a.py::test_flaky"
FAILED_LINE = "FAILED %s - assert 0" % FAIL_ID
FAILING = "def test_flaky():\n    assert 0\n"


class Suite(NamedTuple):
    log: Path
    offsets: Tuple[int, ...]
    codes: Tuple[int, ...]


def run_suite(root: Path, files: Dict[str, str], workers: int = 0, addopts: str = "",
              checks: Optional[str] = None) -> Suite:
    """Run the runner's own pass argvs over ``files`` (under root/tests) into one log.

    ``checks`` is text written first as its own segment, like the CI checks pre-pass.
    """
    (root / "tests").mkdir()
    (root / "pytest.ini").write_text(
        "[pytest]\nmarkers =\n    serial: alone\naddopts = %s\n" % addopts, encoding="utf-8")
    for name, body in files.items():
        (root / "tests" / name).write_text(textwrap.dedent(body), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    log = root / "suite.log"
    log.write_text("", encoding="utf-8")
    offsets, codes = [], []
    if checks is not None:
        offsets.append(0)
        log.write_text(checks, encoding="utf-8")
    for argv in build_passes(sys.executable, ["tests"], workers, False):
        offsets.append(log.stat().st_size)
        with open(log, "ab") as out:
            done = subprocess.run(argv, cwd=root, env=env, stdout=out,
                                  stderr=subprocess.STDOUT, timeout=300)
        codes.append(done.returncode)
    return Suite(log, tuple(offsets), tuple(codes))


def segment(*tail: str, summary: str = "1 failed in 0.10s", before: str = "F") -> str:
    """A hand-written ``-q`` pass log; with the defaults it is accounted."""
    if summary:
        assert _SUMMARY.search(summary), summary
    lines = [before, "=========== short test summary info ===========",
             *(tail or (FAILED_LINE,)), summary]
    return "\n".join(line for line in lines if line) + "\n"


def write_log(root: Path, *segments: str, codes: Sequence[int] = (1,)) -> Suite:
    log = root / "hand.log"
    offsets, size = [], 0
    for text in segments:
        offsets.append(size)
        size += len(text.encode("utf-8"))
    log.write_bytes("".join(segments).encode("utf-8"))
    return Suite(log, tuple(offsets), tuple(codes))


def accounted(suite: Suite, module: Any = runner_report) -> bool:
    return module.accounted(suite.log, suite.offsets, suite.codes)


def mutant(original: str, replacement: str) -> types.ModuleType:
    """``runner_report`` with one substring replaced, exec'd as a fresh module."""
    path = Path(runner_report.__file__)
    source = path.read_text(encoding="utf-8")
    assert source.count(original) == 1, original
    spec = importlib.util.spec_from_file_location("runner_report_mutant", path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(source.replace(original, replacement), str(path), "exec"), module.__dict__)
    return module


def no_banner_check() -> types.ModuleType:
    return mutant("any(_BANNER.match(line) for line in lines)", "False")
