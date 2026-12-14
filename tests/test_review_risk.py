"""review-risk.py classify: signals, combination rules, budget, owner flag, plan mode, and a
real temp-repo run. Two automated mutants prove the budget and no-tests assertions bind."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".claude" / "operations" / "scripts" / "review-risk.py"
T = "tests/test_x.py"


def load(path=SCRIPT):
    spec = importlib.util.spec_from_file_location("review_risk_" + path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(args, cwd):
    env = dict(os.environ, ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=str(cwd))
    return subprocess.run([sys.executable, str(SCRIPT)] + args, cwd=cwd, env=env,
                          capture_output=True, text=True)


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t"] + list(args),
                   cwd=cwd, check=True, capture_output=True)


def risk(mod, paths, added=(), deleted=()):
    return mod.classify([(p, p in deleted) for p in paths], list(added))["risk"]


def check_budget_and_no_tests(mod):
    assert mod.classify([("src/a.py", False), (T, False)], [])["risk"] == "low"
    assert mod.classify([("src/a.py", False)], [])["risk"] == "medium"
    assert mod.classify([("src/a.py", True)], [])["budget"] == {"min": 2, "max": 3}


@pytest.fixture(scope="module")
def mod():
    return load()


@pytest.mark.parametrize("paths,expected", [
    ([T, "db/migrations/001.sql"], "high"),
    ([T, "install.sh"], "high"),
    ([T, "config/app.schema.json"], "high"),
    ([T, ".claude/hooks/x.py"], "medium"),
    ([T, "src/claudekit/cli/main.py"], "medium"),
    ([T, "pyproject.toml"], "medium"),
    ([T] + ["src/f%d.py" % i for i in range(7)], "medium"),
    ([T] + ["src/f%d.py" % i for i in range(14)], "high"),
    ([T, "src/a.py"], "low"),
])
def test_each_signal_alone(mod, paths, expected):
    assert risk(mod, paths) == expected


def test_keyword_signal_is_medium(mod):
    assert risk(mod, [T, "src/a.py"], added=["os.chmod(p, 0o777)"]) == "medium"


def test_two_mediums_give_high(mod):
    assert risk(mod, [T, "pyproject.toml", ".claude/hooks/x.py"]) == "high"


def test_delete_forces_high(mod):
    assert risk(mod, [T, "src/a.py"], deleted=["src/a.py"]) == "high"


def test_no_tests_raises_one_level(mod):
    assert risk(mod, ["src/a.py"]) == "medium"
    assert risk(mod, ["pyproject.toml"]) == "high"
    assert risk(mod, ["pyproject.toml", "x.md"]) == "high"


def test_docs_only_and_empty_stay_low(mod):
    assert risk(mod, ["README.md", "docs/a.txt", ".claude/plans/p.md"]) == "low"
    assert risk(mod, []) == "low"


@pytest.mark.parametrize("level,budget", [("low", (1, 2)), ("medium", (1, 3)), ("high", (2, 3))])
def test_budget_per_level(mod, level, budget):
    got = mod.classify([("README.md", False)], [], owner_risk=level)["budget"]
    assert (got["min"], got["max"]) == budget


def test_owner_flag_downgrade_prints_note(tmp_path):
    (tmp_path / "plan.md").write_text("Files: src/a.py (delete), tests/test_a.py\n")
    out = run(["classify", "--plan", "plan.md", "--risk", "low", "--json"], tmp_path)
    data = json.loads(out.stdout)
    assert data["downgraded"] is True and data["source"] == "owner-flag"
    text = run(["classify", "--plan", "plan.md", "--risk", "low"], tmp_path).stdout
    assert "NOTE: risk downgraded from high by --risk" in text


def test_plan_mode_reads_files_line(tmp_path):
    (tmp_path / "plan.md").write_text("Tier: 3\nFiles: src/a.py (delete), tests/test_a.py\n")
    data = json.loads(run(["classify", "--plan", "plan.md", "--json"], tmp_path).stdout)
    assert data["risk"] == "high" and "delete" in data["signals"]


@pytest.mark.parametrize("args", [[], ["--range", "HEAD", "--plan", "p.md"],
                                  ["--range", "nope..alsono"], ["--plan", "missing.md"]])
def test_bad_input_exits_2(tmp_path, args):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    out = run(["classify"] + args, tmp_path)
    assert out.returncode == 2 and out.stderr.startswith("ERROR:")


def test_real_repo_deletion_is_high_and_state_written(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("x = 1\n")
    git(tmp_path, "add", "."), git(tmp_path, "commit", "-qm", "one")
    (tmp_path / "a.py").unlink()
    git(tmp_path, "commit", "-qam", "two")
    data = json.loads(run(["classify", "--range", "HEAD~1..HEAD", "--json"], tmp_path).stdout)
    assert data["risk"] == "high" and data["budget"] == {"min": 2, "max": 3}
    state = json.loads((tmp_path / ".claude/hooks/.state/review-risk.json").read_text())
    assert state["HEAD~1..HEAD"]["risk"] == "high"


def test_mutants_fail_the_assertions(tmp_path):
    check_budget_and_no_tests(load())
    src = SCRIPT.read_text()
    for i, (old, new) in enumerate((('"high": (2, 3)', '"high": (1, 3)'),
                                    ("idx = min(2, idx + 1)", "idx = min(2, idx + 0)"))):
        mutated = src.replace(old, new)
        assert mutated != src
        path = tmp_path / ("mutant%d.py" % i)
        path.write_text(mutated)
        with pytest.raises(AssertionError):
            check_budget_and_no_tests(load(path))
