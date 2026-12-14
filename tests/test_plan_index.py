"""Behavioural proof that `gen-plan-index.py` DERIVES plan state from evidence.

Every test builds a throwaway tree, runs the real script as a subprocess, and
asserts on the state it reports. Nothing touches the repo's own `.claude/plans/`
or mutates real git history -- each fixture is its own `git init` under `tmp_path`.

There are three states: `open`, `executed` (a `Plan-Id:` trailer commit) and
`legacy` (archived, no trailer). Approval records are local and gitignored, so
they are never an input: the index must read the same in a fresh clone. The index
itself is a local, gitignored file, so `--check` validates derivation, not a copy.
"""
import os
import shutil
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = os.path.join(REPO_ROOT, "scripts", "gen-plan-index.py")

PLAN_BODY = "# Implementation Plan: fixture\n\nBody.\n"


def git(root, *args):
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "f@example.com",
        "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "f@example.com",
        "GIT_CONFIG_GLOBAL": os.path.join(str(root), ".gitconfig-none"),
        "GIT_CONFIG_SYSTEM": os.path.join(str(root), ".gitconfig-none"),
    })
    return subprocess.run(["git", "-C", str(root), *args],
                          capture_output=True, text=True, env=env, check=True)


@pytest.fixture()
def tree(tmp_path):
    """An isolated repo carrying the script under test and one fixture plan."""
    root = tmp_path / "tree"
    (root / "scripts").mkdir(parents=True)
    (root / ".claude" / "plans" / "archive").mkdir(parents=True)
    (root / ".claude" / "reports" / "reviews").mkdir(parents=True)
    shutil.copy(SCRIPT, root / "scripts" / "gen-plan-index.py")
    (root / ".claude" / "plans" / "plan-fixture-plan.md").write_text(PLAN_BODY)
    git(root, "init", "-q", "-b", "main")
    return root


def run(root, *args):
    return subprocess.run(
        [sys.executable, str(root / "scripts" / "gen-plan-index.py"), *args],
        cwd=str(root), capture_output=True, text=True,
    )


def state_of(root, plan_rel="plan-fixture-plan.md"):
    """The state the generator reports for one plan, read from INDEX.md."""
    assert run(root).returncode == 0
    index = (root / ".claude" / "plans" / "INDEX.md").read_text()
    for line in index.splitlines():
        if f"`.claude/plans/{plan_rel}`" in line:
            return line.split("|")[2].strip().strip("`")
    raise AssertionError(f"{plan_rel} missing from INDEX.md:\n{index}")


def commit_with_trailer(root, slug="fixture-plan"):
    (root / "touched.txt").write_text("changed\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", f"feat: do the thing\n\nPlan-Id: {slug}\n")


# --- open ---------------------------------------------------------------------

def test_plan_without_a_trailer_is_open(tree):
    assert state_of(tree) == "open"


def test_an_approval_record_does_not_change_the_state(tree):
    """Approval is local; it must never reach the index."""
    record = tree / ".claude" / "reports" / "reviews" / "fixture-plan.plan.json"
    record.write_text("{}\n")
    assert state_of(tree) == "open"


# --- Plan-Id trailer ----------------------------------------------------------

def test_plan_id_trailer_commit_yields_executed(tree):
    commit_with_trailer(tree)
    assert state_of(tree) == "executed"


def test_a_commit_without_the_trailer_is_not_executed(tree):
    """Pins that the trailer, not the mere existence of history, is the evidence."""
    (tree / "touched.txt").write_text("changed\n")
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "feat(fixture): no trailer here")
    assert state_of(tree) != "executed"


# --- the --check gate ---------------------------------------------------------

def test_check_passes_without_an_index_and_does_not_create_one(tree):
    result = run(tree, "--check")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK" in result.stdout
    assert not (tree / ".claude" / "plans" / "INDEX.md").exists()


def test_check_ignores_a_garbage_index(tree):
    """The index is an output, never an input: its content cannot fail the gate."""
    index = tree / ".claude" / "plans" / "INDEX.md"
    index.write_text("not an index\n")
    assert run(tree, "--check").returncode == 0
    assert index.read_text() == "not an index\n"


def test_check_reds_on_a_slug_in_both_plans_and_archive(tree):
    src = tree / ".claude" / "plans" / "plan-fixture-plan.md"
    shutil.copy(src, tree / ".claude" / "plans" / "archive" / "plan-fixture-plan.md")
    result = run(tree, "--check")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "fixture-plan" in result.stderr


def test_check_reds_on_a_shallow_clone(tree, tmp_path):
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "chore: add script and plan")
    commit_with_trailer(tree)
    clone = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{tree}", str(clone)],
                   capture_output=True, text=True, check=True)
    shallow = git(clone, "rev-parse", "--is-shallow-repository")
    assert shallow.stdout.strip() == "true"
    result = run(clone, "--check")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "shallow" in result.stderr
    assert run(clone).returncode == 0


# --- archive / legacy ---------------------------------------------------------

def test_archived_plan_without_a_trailer_is_legacy(tree):
    src = tree / ".claude" / "plans" / "plan-fixture-plan.md"
    dest = tree / ".claude" / "plans" / "archive" / "plan-old-thing.md"
    shutil.copy(src, dest)
    assert state_of(tree, "archive/plan-old-thing.md") == "legacy"


def test_archived_plan_with_a_trailer_is_executed_not_legacy(tree):
    dest = tree / ".claude" / "plans" / "archive" / "plan-old-thing.md"
    dest.write_text(PLAN_BODY)
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "chore: land it\n\nPlan-Id: old-thing\n")
    assert state_of(tree, "archive/plan-old-thing.md") == "executed"


# --- tracked vs working tree --------------------------------------------------
# The local INDEX.md lists what the REPO holds, not scratch drafts in the tree.

def test_untracked_plan_gets_no_row_once_plans_are_tracked(tree):
    git(tree, "add", "-A")
    git(tree, "commit", "-q", "-m", "chore: track the fixture plan")
    (tree / ".claude" / "plans" / "plan-scratch-draft.md").write_text(PLAN_BODY)
    assert run(tree).returncode == 0
    index = (tree / ".claude" / "plans" / "INDEX.md").read_text()
    assert "plan-scratch-draft.md" not in index
    assert "plan-fixture-plan.md" in index


def test_filter_stays_off_without_a_git_repo(tmp_path):
    """An installed user project is often not a repo at all."""
    root = tmp_path / "nogit"
    (root / "scripts").mkdir(parents=True)
    (root / ".claude" / "plans" / "archive").mkdir(parents=True)
    shutil.copy(SCRIPT, root / "scripts" / "gen-plan-index.py")
    (root / ".claude" / "plans" / "plan-fixture-plan.md").write_text(PLAN_BODY)
    assert not (root / ".git").exists()
    assert state_of(root) == "open"
