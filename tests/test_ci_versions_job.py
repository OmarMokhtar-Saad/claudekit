"""The `versions` job runs Python 3.9/3.10/3.13 on Linux, nightly and manual only.

macOS tests only 3.12 (see the `test` job); together the jobs must still cover every
supported version. These tests read ci.yml as text and pin the shape of the `versions` job.
"""

import re

from test_ci_parallel_suite import _job_block, _passes

V = _job_block("versions")
IF_LINE = "    if: ${{ github.event_name == 'schedule' || github.event_name == 'workflow_dispatch' }}\n"
MATRIX = "        python-version: ['3.9', '3.10', '3.13']\n"
RUFF_PIN = re.compile(r"pip install ruff==[\d.]+")


def test_versions_runs_on_linux_only():
    assert re.search(r"^    runs-on: ubuntu-24.04$", V, re.M)
    assert not re.search(r"runs-on:.*macos", V)


def test_versions_matrix_is_the_three_other_versions():
    assert MATRIX in V


def test_versions_runs_only_nightly_and_manual():
    assert IF_LINE in V


def test_versions_has_both_suite_passes():
    parallel, serial = _passes("versions")
    assert "-n auto --dist loadfile" in parallel
    assert "pytest tests/ " in parallel
    assert " -n" not in serial
    assert "if: ${{ !cancelled() }}" in V.split("Run the timing-bound tests (serial)", 1)[1]


def test_every_supported_version_is_covered():
    matrix = re.search(r"^ +python-version: \[(.*?)\]$", V, re.M).group(1)
    got = {v.strip("' ") for v in matrix.split(",")}
    macos = re.search(r"^ +python-version: \[(.*?)\]$", _job_block("test"), re.M).group(1)
    got |= {v.strip("' ") for v in macos.split(",")}
    assert got == {"3.9", "3.10", "3.12", "3.13"}
    assert "python-version: '3.12'" in _job_block("coverage")


def test_versions_installs_the_same_tools_as_test():
    assert "pip install --require-hashes -r tests/requirements.txt" in V
    assert "apt-get install -y shellcheck" in V
    pin = RUFF_PIN.search(V)
    assert pin and pin.group(0) in _job_block("test")


def test_every_pr_proves_the_lock_installs_on_the_oldest_python():
    """The 3.9 leg is nightly only, so a PR that locks a 3.10+ package looked green (#216)."""
    step = _job_block("coverage").split("- name: The test lock must install on Python 3.9\n", 1)[1]
    step = step.split("      - name:", 1)[0]
    oldest = re.search(r"^ +python-version: \['([\d.]+)'", V, re.M).group(1)
    assert f"--python-version {oldest} " in step
    for flag in ("pip download", "--only-binary=:all:", "--no-deps", "--require-hashes",
                 "-r tests/requirements.txt"):
        assert flag in step
    assert " if:" not in step and "continue-on-error" not in step
