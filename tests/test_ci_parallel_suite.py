"""The CI test suite runs as a parallel pass plus a serial pass; neither may vanish.

If the `serial` pass were dropped, the timing-bound tests would silently stop running.
If it gained `-n`, they would flake again. These tests read ci.yml as text (PyYAML is not
a test dependency) and pin the shape of both passes in `test` and `coverage`, the macOS
runner, the version expression, and that the two parts together are the whole suite.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"
PYTEST_CMD = re.compile(r"pytest (tests/|\$FILES)")


def _ci_text():
    return CI.read_text(encoding="utf-8")


def _job_block(name):
    m = re.search(rf"^  {name}:\n(.*?)(?=^  [a-z][\w-]*:\n)", _ci_text(), re.S | re.M)
    assert m, f"no {name} job"
    return m.group(1)


def _pytest_commands(block):
    """Every `pytest tests/` or `pytest $FILES` command, continuation lines joined."""
    joined = re.sub(r"\\\n\s*", " ", block)
    return [ln.strip() for ln in joined.splitlines() if PYTEST_CMD.search(ln)]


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


def test_serial_step_runs_once_on_part_one_after_a_red_parallel_step():
    block = _job_block("test")
    step = block[block.index("(serial)") :]
    assert "if: ${{ !cancelled() && matrix.part == 1 }}" in step.split("run:")[0]
    _, serial = _passes("test")
    assert "pytest tests/ " in serial + " "  # the whole folder, not the part's files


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


def test_test_job_runs_on_macos_and_never_names_ubuntu():
    block = _job_block("test")
    assert re.search(r"^    runs-on: macos-latest$", block, re.M)
    assert "ubuntu" not in block


def test_version_expression_is_four_versions_nightly_and_312_otherwise():
    m = re.search(
        r"^        python-version: \$\{\{ fromJSON\(contains\(fromJSON\('(\[.*?\])'\), "
        r"github\.event_name\) && '(\[.*?\])' \|\| '(\[.*?\])'\) \}\}$",
        _job_block("test"),
        re.M,
    )
    assert m, "python-version expression changed shape"
    events, nightly, other = (json.loads(g) for g in m.groups())
    assert events == ["schedule", "workflow_dispatch"]
    assert nightly == ["3.9", "3.10", "3.12", "3.13"]
    assert other == ["3.12"]


def test_coverage_is_the_linux_py312_suite():
    block = _job_block("coverage")
    assert re.search(r"^    runs-on: ubuntu-latest$", block, re.M)
    assert re.search(r"^          python-version: '3\.12'$", block, re.M)


def test_coverage_suite_runs_after_a_red_gate():
    steps = re.split(r"(?m)^(?=      - )", _job_block("coverage"))
    suite = [s for s in steps if "pytest tests/" in s]
    assert len(suite) == 2
    assert all("        if: ${{ !cancelled() }}\n" in s for s in suite)


def _parts():
    m = re.search(r"^        part: \[([\d, ]+)\]$", _job_block("test"), re.M)
    assert m, "no part: list"
    return [p.strip() for p in m.group(1).split(",")]


def _split_script():
    """The parallel step's script, its pytest line replaced by an echo of $FILES."""
    block = _job_block("test")
    step = next(s for s in re.split(r"(?m)^(?=      - )", block) if "(parallel)" in s)
    body = step.split("        run: |\n", 1)[1].splitlines()
    lines = [ln.strip() for ln in body if ln.strip()]
    assert sum("-m pytest" in ln for ln in lines) == 1
    return "\n".join('echo "RAN:$FILES"' if "-m pytest" in ln else ln for ln in lines)


def _run_part(part, cwd):
    return subprocess.run(
        ["bash", "-eo", "pipefail", "-c", _split_script()],
        cwd=cwd,
        env={"PATH": "/usr/bin:/bin", "PART": part},
        capture_output=True,
        text=True,
    )


def test_the_parts_together_are_every_test_file_once():
    parts = _parts()
    assert len(parts) == 2
    seen = []
    for part in parts:
        res = _run_part(part, ROOT)
        assert res.returncode == 0, res.stderr
        seen.append(res.stdout.strip().removeprefix("RAN:").split())
    union = [f for files in seen for f in files]
    assert len(union) == len(set(union)), "a file is in two parts"
    every = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py"))
    assert sorted(union) == every


def test_script_stops_before_pytest_when_tests_folder_is_empty(tmp_path):
    (tmp_path / "tests").mkdir()
    for part in _parts():
        res = _run_part(part, tmp_path)
        assert res.returncode != 0
        assert "RAN:" not in res.stdout


def test_script_stops_before_pytest_when_a_part_gets_no_file(tmp_path):
    """One file: part 2 gets nothing, `ls` succeeds and `awk` prints nothing."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_only.py").write_text("", encoding="utf-8")
    assert "2" in _parts()
    res = _run_part("2", tmp_path)
    assert res.returncode != 0
    assert "RAN:" not in res.stdout
    ok = _run_part("1", tmp_path)
    assert ok.returncode == 0
    assert "tests/test_only.py" in ok.stdout
