"""The CI test suite runs as a parallel pass plus a serial pass; neither may vanish.

If the `serial` pass were dropped, the timing-bound tests would silently stop running.
If it gained `-n`, they would flake again. These tests read ci.yml as text (PyYAML is not
a test dependency) and pin the shape of both passes in `test` and `coverage`.
"""

import json
import re
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
REDUCED_OS = (
    "${{ contains(fromJSON('[\"schedule\", \"workflow_dispatch\"]'), github.event_name)"
    " && 'none' || 'macos-latest' }}"
)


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
def test_macos_legs_dropped_except_nightly_and_manual(py):
    assert (REDUCED_OS, py) in _exclude_rows()


def test_exactly_three_macos_exclude_rows_with_reduced_os():
    rows = [(os_, py) for os_, py in _exclude_rows() if os_ != "ubuntu-latest"]
    assert len(rows) == 3, rows
    assert all(os_ == REDUCED_OS for os_, _ in rows)


def test_reduced_os_expression_parts_in_order():
    events = re.search(r"fromJSON\('(\[.*?\])'\)", REDUCED_OS).group(1)
    assert json.loads(events) == ["schedule", "workflow_dispatch"]
    tail = REDUCED_OS.split("github.event_name)", 1)[1]
    assert tail.index("'none'") < tail.index("'macos-latest'")


def _on_block():
    m = re.search(r"^on:\n((?:[ \t]+.*\n|[ \t]*\n)+)", _ci_text(), re.M)
    assert m, "no on: block"
    return "\n".join(ln for ln in m.group(1).splitlines() if not ln.lstrip().startswith("#"))


def test_on_block_has_one_nightly_cron_and_manual_dispatch():
    on = _on_block()
    sched = re.search(r"^  schedule:\n((?:    .*\n?)+)", on + "\n", re.M)
    assert sched, "no schedule: key directly under on:"
    crons = [ln for ln in sched.group(1).splitlines() if ln.strip().startswith("- cron:")]
    assert len(crons) == 1, crons
    assert crons[0].strip() == "- cron: '17 1 * * *'"
    assert re.search(r"^  workflow_dispatch:", on, re.M)


def test_macos_py312_is_never_excluded():
    assert all(py != "3.12" for os_, py in _exclude_rows() if os_ != "ubuntu-latest")


def test_linux_py312_leg_moved_to_coverage():
    """Excluded from the matrix only because `coverage` runs the same suite on it."""
    assert ("ubuntu-latest", "3.12") in _exclude_rows()
    block = _job_block("coverage")
    assert re.search(r"^    runs-on: ubuntu-latest$", block, re.M)
    assert re.search(r"^          python-version: '3\.12'$", block, re.M)


def test_coverage_suite_runs_after_a_red_gate():
    steps = re.split(r"(?m)^(?=      - )", _job_block("coverage"))
    suite = [s for s in steps if "pytest tests/" in s]
    assert len(suite) == 2
    assert all("        if: ${{ !cancelled() }}\n" in s for s in suite)


def test_no_unconditional_macos_exclude():
    assert all(os_ != "macos-latest" for os_, _ in _exclude_rows())
