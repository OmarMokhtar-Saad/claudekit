"""Marker and base-resolution cases for scripts/check-ceiling-raise.py (real git repos)."""

import subprocess
import sys

from ceiling_raise_helpers import LINT, SCRIPT, commit, git, lint_json, make_repo, run_gate

RAISE = {LINT: lint_json(budget=50)}


def test_trailer_allows_and_prints_reason(tmp_path):
    root, base = make_repo(tmp_path)
    commit(root, RAISE, "raise\n\nCeiling-Raise: %s needed for new commands" % LINT)
    p = run_gate(root, base)
    assert p.returncode == 0, p.stdout
    assert "ALLOWED" in p.stdout and "needed for new commands" in p.stdout


def test_empty_reason_fails(tmp_path):
    root, base = make_repo(tmp_path)
    commit(root, RAISE, "raise\n\nCeiling-Raise: %s   " % LINT)
    assert run_gate(root, base).returncode == 1


def test_trailer_for_different_file_fails(tmp_path):
    root, base = make_repo(tmp_path)
    commit(root, RAISE, "raise\n\nCeiling-Raise: other.json because")
    assert run_gate(root, base).returncode == 1


def test_regex_metachar_path_matches_literally(tmp_path):
    root, base = make_repo(tmp_path)
    commit(root, RAISE, "raise\n\nCeiling-Raise: .claude/lint-baselinexjson why")
    assert run_gate(root, base).returncode == 1
    commit(root, {"README.md": "y"}, "more\n\nCeiling-Raise: %s why" % LINT)
    assert run_gate(root, base).returncode == 0


def test_option_like_and_missing_base_rejected(tmp_path):
    root, _ = make_repo(tmp_path)
    for bad in ("--upload-pack=x", "no-such-ref"):
        arg = "--base=" + bad
        base_args = [sys.executable, str(SCRIPT), "--root", str(root), arg]
        p = subprocess.run(base_args + ["--require-baseline"], capture_output=True, text=True)
        assert p.returncode == 1 and "SKIP" in p.stdout, p.stdout
        assert subprocess.run(base_args, capture_output=True, text=True).returncode == 0


def test_trailer_at_or_before_base_does_not_count(tmp_path):
    root, _ = make_repo(tmp_path)
    commit(root, {"README.md": "z"}, "old\n\nCeiling-Raise: %s why" % LINT)
    base = git(root, "rev-parse", "HEAD").strip()
    commit(root, RAISE, "raise without marker")
    assert run_gate(root, base).returncode == 1


def test_base_equals_head_skips(tmp_path):
    root, base = make_repo(tmp_path)
    assert run_gate(root, base).returncode == 0
    p = run_gate(root, base, "--require-baseline")
    assert p.returncode == 1 and "SKIP" in p.stdout


def test_auto_resolves_through_origin_main(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    root, _ = make_repo(tmp_path / "work")
    git(root, "remote", "add", "origin", str(remote))
    git(root, "push", "-q", "origin", "main")
    git(root, "fetch", "-q", "origin")
    git(root, "checkout", "-q", "-b", "feature")
    commit(root, RAISE)
    p = run_gate(root, "auto", "--require-baseline")
    assert p.returncode == 1 and "new_command_budget" in p.stdout, p.stdout
