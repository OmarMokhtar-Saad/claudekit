"""The `checks` job replaced eight small jobs; none of their checks may vanish or hide.

Every command that moved has a row below, so deleting its step from ci.yml turns a test
red. These tests read ci.yml as text (PyYAML is not a test dependency).
"""

import re
from pathlib import Path

import pytest

CI = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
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
    ("Plan lifecycle index matches derived state",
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
]


def _job(name):
    text = CI.read_text(encoding="utf-8")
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
