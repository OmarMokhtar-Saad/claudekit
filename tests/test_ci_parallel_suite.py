"""The CI test suite runs as a parallel pass plus a serial pass; neither may vanish.

If the `serial` pass were dropped, the timing-bound tests would silently stop running.
If it gained `-n`, they would flake again. These tests read ci.yml as text (PyYAML is not
a test dependency) and pin the shape of both passes in `test` and `coverage`.
"""

import re
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
PR_OS = "${{ github.event_name == 'pull_request' && 'macos-latest' || 'none' }}"


def _ci_text():
    return CI.read_text(encoding="utf-8")


def _job_block(name):
    m = re.search(rf"^  {name}:\n(.*?)(?=^  [a-z][\w-]*:\n)", _ci_text(), re.S | re.M)
    assert m, f"no {name} job"
    return m.group(1)


def _pytest_commands(block):
    """Every `pytest tests/` command in the block, continuation lines joined."""
    joined = re.sub(r"\\\n\s*", " ", block)
    return [ln.strip() for ln in joined.splitlines() if "pytest tests/" in ln]


def _passes(job):
    """(parallel, serial) commands of a job; exactly one of each."""
    cmds = _pytest_commands(_job_block(job))
    parallel = [c for c in cmds if '-m "not serial"' in c]
    serial = [c for c in cmds if re.search(r"-m serial\b", c)]
    assert len(parallel) == 1, f"{job}: expected one parallel pass, got {parallel}"
    assert len(serial) == 1, f"{job}: expected one serial pass, got {serial}"
    assert len(cmds) == 2, f"{job}: unexpected extra pytest command in {cmds}"
    return parallel[0], serial[0]


@pytest.mark.parametrize("job", ["test", "coverage"])
def test_parallel_pass_uses_xdist_loadfile(job):
    parallel, _ = _passes(job)
    assert "-n auto" in parallel
    assert "--dist loadfile" in parallel


@pytest.mark.parametrize("job", ["test", "coverage"])
def test_serial_pass_is_not_parallel(job):
    _, serial = _passes(job)
    assert not re.search(r"(^|\s)(-n|--numprocesses)\b", serial)
    assert "--dist" not in serial


def test_coverage_second_pass_combines_and_checks_floor_once():
    parallel, serial = _passes("coverage")
    assert "--cov-append" in serial
    assert "--cov-fail-under=85" in serial
    assert "--cov-fail-under" not in parallel


def test_serial_step_runs_after_a_red_parallel_step():
    block = _job_block("test")
    step = block[block.index("(serial)") :]
    assert "if: ${{ !cancelled() }}" in step.split("run:")[0]


def _exclude_rows():
    block = _job_block("test")
    m = re.search(r"^        exclude:\n(.*?)(?=^        include:)", block, re.S | re.M)
    assert m, "no exclude list"
    rows = re.findall(r"- os: (.+)\n\s+python-version: '([\d.]+)'", m.group(1))
    return [(os_.strip(), py) for os_, py in rows]


@pytest.mark.parametrize("py", ["3.9", "3.10", "3.13"])
def test_macos_excluded_only_on_pull_requests(py):
    assert (PR_OS, py) in _exclude_rows()


def test_macos_py312_is_never_excluded():
    assert all(py != "3.12" for _, py in _exclude_rows())


def test_no_unconditional_macos_exclude():
    assert all(os_ != "macos-latest" for os_, _ in _exclude_rows())
