"""The `checks` job replaced eight small jobs; none of their checks may vanish or hide.

Every command that moved has a row below, so deleting its step from ci.yml turns a test
red. `ci-ok` sums up every ci.yml job, and all workflows share a few safety settings.
These tests read the workflows as text (PyYAML is not a test dependency).
"""

import json
import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
WORKFLOWS = sorted(CI.parent.glob("*.yml"))
SETUP_STEPS = ("Install linters", "Install shellcheck")
NOT_CANCELLED = "        if: ${{ !cancelled() }}\n"

# (step name, a line its `run:` must contain)
MOVED = [
    ("ruff", "run: ruff check src/ tests/ scripts/ .claude/operations/scripts/"),
    ("codex-mirror-drift", "run: python3 scripts/gen-agents-mirror.py --check"),
    ("mypy", "run: mypy"),
    ("Component counts match the filesystem", "run: python3 scripts/gen-docs.py --check"),
    ("Model policy matches agent frontmatter", "run: python3 scripts/gen-model-policy.py --check"),
    ("Always-on context floor within budget",
     "run: python3 scripts/check-context-floor.py --check"),
    ("Every rule has exactly one owner file", "run: python3 scripts/check-rule-owners.py --check"),
    ("Plan tree derives a lifecycle state (full history, no duplicate slugs)",
     "run: python3 scripts/gen-plan-index.py --check"),
    ("Prompt corpus lint (command budget, skill tool grants, triggers)",
     "run: PYTHONPATH=src python3 -m claudekit.cli.main lint"),
    ("Every hook referenced in settings.json exists",
     "missing = [h for h in sorted(refs) if not Path(\".claude/hooks\", h).exists()]"),
    ("Check install script", "run: shellcheck install.sh"),
    ("Check hook scripts", 'shellcheck "$f"'),
    ("No --dangerously-skip-permissions in shipped assets",
     "hits=$(grep -rnE 'claude[^|]*--dangerously-skip-permissions' \\"),
    ("Verify operations scripts", "test -f .claude/operations/scripts/review-record.py"),
    ("Test install script help", "run: bash install.sh --help"),
    ("Registry matches the filesystem (skills + agents)",
     "run: python3 scripts/gen-registry.py --check"),
    ("Kit history covers the latest release", "run: python3 scripts/gen-kit-history.py --check"),
    ("Every workflow action is SHA-pinned",
     "unpinned=$(grep -rnE '^[[:space:]]*(- )?uses:' .github/workflows/ \\"),
    ("MCP template carries no floating versions",
     'floating=$(grep -rn "@latest" templates/mcp/ || true)'),
    ("Changelog files are well formed", "run: python3 scripts/build-changelog.py --check"),
]


def _jobs_text(path):
    return path.read_text(encoding="utf-8").split("\njobs:\n", 1)[1]


def _job_names(path):
    return re.findall(r"^  ([\w-]+):\n", _jobs_text(path), re.M)


def _job(name, path=CI):
    text = _jobs_text(path)
    m = re.search(rf"^  {re.escape(name)}:\n(.*?)(?=^  \S[^\n]*:\n|\Z)", text, re.M | re.S)
    assert m, f"no {name} job"
    return m.group(1)


def _named_steps(name):
    """{step name: step text} for a job's named steps, comments left out."""
    steps = {}
    for step in re.split(r"(?m)^(?=      - )", _job(name))[1:]:
        m = re.match(r"      - name: (.+)\n", step)
        if m:
            kept = [ln for ln in step.splitlines(True) if not ln.lstrip().startswith("#")]
            steps[m.group(1)] = "".join(kept)
    return steps


@pytest.mark.parametrize("name,line", MOVED, ids=[name for name, _ in MOVED])
def test_moved_check_still_runs(name, line):
    step = _named_steps("checks").get(name)
    assert step, f"checks has no step named {name!r}"
    assert line in [ln.strip() for ln in step.splitlines()], step


def test_every_check_step_is_listed_here():
    names = [n for n in _named_steps("checks") if n not in SETUP_STEPS]
    assert names == [name for name, _ in MOVED]


def test_a_red_check_does_not_hide_the_others():
    for name, step in _named_steps("checks").items():
        if name not in SETUP_STEPS:
            assert NOT_CANCELLED in step, f"{name!r} is skipped after a red step"


def test_checks_has_the_full_history_its_generators_read():
    checkout = _job("checks").split("- name:", 1)[0]
    assert re.search(r"^          fetch-depth: 0\b", checkout, re.M)


def test_no_check_step_is_advisory():
    assert "continue-on-error" not in _job("checks")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_job_has_a_time_limit(path):
    names = _job_names(path)
    assert names
    for name in names:
        assert re.search(r"^    timeout-minutes: \d+$", _job(name, path), re.M), name


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_checkout_leaves_the_token_behind(path):
    for name in _job_names(path):
        for step in re.split(r"(?m)^(?=      - )", _job(name, path))[1:]:
            if "uses: actions/checkout@" in step:
                assert "\n          persist-credentials: false\n" in step, name


def test_ci_ok_waits_for_every_other_job():
    block = _job("ci-ok")
    needs = re.search(r"^    needs: \[(.+)\]$", block, re.M).group(1).split(", ")
    assert sorted(needs) == sorted(n for n in _job_names(CI) if n != "ci-ok")
    assert "versions" in needs
    assert "    if: ${{ always() }}\n" in block
    assert "\n          NEEDS: ${{ toJSON(needs) }}\n" in block
    assert "\n          EVENT: ${{ github.event_name }}\n" in block


@pytest.mark.parametrize("result,code", [
    ("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1)])
def test_ci_ok_is_green_only_when_every_job_succeeded(result, code):
    script = textwrap.dedent(_job("ci-ok").split("        run: |\n", 1)[1])
    needs = {"test": {"result": "success"}, "checks": {"result": result}}
    r = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True,
                       env={**os.environ, "NEEDS": json.dumps(needs)}, timeout=60)
    assert r.returncode == code, r.stdout + r.stderr
    assert result in r.stdout


@pytest.mark.parametrize("event,job,result,code", [
    ("push", "test", "skipped", 0), ("push", "test", "success", 0),
    ("pull_request", "test", "skipped", 0), ("schedule", "test", "skipped", 1),
    ("workflow_dispatch", "test", "skipped", 1), ("push", "coverage", "skipped", 1),
    ("push", "checks", "skipped", 1), ("push", "test", "cancelled", 1),
    ("push", "test", "failure", 1),
    ("pull_request", "test", "failure", 1), ("pull_request", "test", "cancelled", 1), ("push", "versions", "skipped", 0),
    ("pull_request", "versions", "skipped", 0), ("schedule", "versions", "skipped", 1),
    ("workflow_dispatch", "versions", "skipped", 1),
    ("pull_request", "versions", "failure", 1), ("schedule", "versions", "cancelled", 1)])
def test_ci_ok_accepts_only_the_listed_skips(event, job, result, code):
    block = _job("ci-ok")
    names = re.search(r"^    needs: \[(.+)\]$", block, re.M).group(1).split(", ")
    needs = {n: {"result": result if n == job else "success"} for n in names}
    script = textwrap.dedent(block.split("        run: |\n", 1)[1])
    r = subprocess.run(["bash", "-e", "-c", script], capture_output=True, text=True,
                       env={**os.environ, "NEEDS": json.dumps(needs), "EVENT": event},
                       timeout=60)
    assert r.returncode == code, r.stdout + r.stderr


def test_a_red_suite_pass_stops_the_release():
    steps = re.split(r"(?m)^(?=      - )", _job("release", CI.parent / "release.yml"))
    suite = [s for s in steps if "pytest tests/" in s]
    assert len(suite) == 2
    assert '-m "not serial" -n auto --dist loadfile\n' in suite[0]
    assert "-m serial\n" in suite[1]
    for step in suite:
        assert "        if:" not in step and "continue-on-error" not in step


def test_leftover_changelog_files_stop_the_release():
    steps = re.split(r"(?m)^(?=      - )", _job("release", CI.parent / "release.yml"))
    found = [i for i, s in enumerate(steps) if "build-changelog.py --released" in s]
    assert len(found) == 1
    publish = [i for i, s in enumerate(steps) if "Publish to PyPI (Trusted Publishing)" in s]
    assert publish and found[0] < publish[0]
    assert "        if:" not in steps[found[0]] and "continue-on-error" not in steps[found[0]]
