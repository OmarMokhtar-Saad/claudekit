"""The fail-open gates load the validator WITH its sibling modules.

These tests run on the unsplit tree and on the split tree; the sibling-dependent ones skip
themselves while only one module exists.
"""
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from validator_tree_helpers import (  # noqa: E402
    ENTRY,
    REPO_ROOT,
    VALIDATOR_DIR,
    VALIDATOR_MODULES,
    mutated_validator,
    replace_span,
)

SCRIPTS = REPO_ROOT / "scripts"
SPLIT = len(VALIDATOR_MODULES) > 1
needs_split = pytest.mark.skipif(not SPLIT, reason="validator is still one file")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is absent")


def _script(filename: str, name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


DIFF = _script("check-validator-differential.py", "loaders_differential")
BASH = _script("check-validator-vs-bash.py", "loaders_vs_bash")
BOTH = pytest.mark.parametrize("script", [DIFF, BASH], ids=["differential", "vs_bash"])


def _empty_blocklist(files):
    replace_span(files, "BLOCKLIST = {", "}", "BLOCKLIST = set()")


@BOTH
def test_a_reload_under_the_same_name_does_not_see_stale_submodules(script, tmp_path):
    mutant = mutated_validator(tmp_path, _empty_blocklist)
    first = script._load("cv_x", mutant)
    second = script._load("cv_x", VALIDATOR_DIR / ENTRY)
    assert first.BLOCKLIST == set()
    assert second.BLOCKLIST


@BOTH
def test_a_failed_load_leaves_nothing_in_sys_modules(script, tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('boom')\n")
    with pytest.raises(RuntimeError):
        script._load("cv_bad", bad)
    assert not [k for k in sys.modules if k == "cv_bad" or k.startswith("cv_bad.")]


def test_vs_bash_loads_a_mutant_tree_and_validates(tmp_path):
    mutant = mutated_validator(tmp_path, _empty_blocklist)
    module = BASH._load("cv_mutant_tree", mutant)
    assert module.CommandValidator().validate("ls")[0] in (True, False)


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
        cwd=repo, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def _repo(tmp_path: Path, omit: str = "") -> str:
    """Commit 1 = the security dir (minus `omit`); then the full tree plus a comment = HEAD."""
    repo = tmp_path / "repo"
    dest = repo / "src" / "claudekit" / "security"
    dest.mkdir(parents=True)
    _git(repo, "init", "-q")
    for name in VALIDATOR_MODULES:
        if name != omit:
            shutil.copy(VALIDATOR_DIR / name, dest / name)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "one")
    first = _git(repo, "rev-parse", "HEAD")
    for name in VALIDATOR_MODULES:
        shutil.copy(VALIDATOR_DIR / name, dest / name)
    with (dest / ENTRY).open("a") as handle:
        handle.write("\n# touched\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "two")
    return first


@needs_git
@needs_split
def test_a_baseline_from_a_split_shaped_ref_loads_its_siblings(tmp_path):
    first = _repo(tmp_path)
    report = DIFF.run(first, 2, tmp_path / "repo")
    assert report["status"] == "pass", report


@needs_git
@needs_split
def test_a_missing_baseline_sibling_is_skipped_and_fails_require_baseline(
        tmp_path, monkeypatch):
    first = _repo(tmp_path, omit="heredoc.py")
    report = DIFF.run(first, 2, tmp_path / "repo")
    assert report["status"] == "skipped", report
    assert "heredoc" in report["reason"]
    monkeypatch.setattr(DIFF, "_repo_root", lambda: tmp_path / "repo")
    monkeypatch.setattr(sys, "argv", ["check", "--baseline", first, "--max-len", "2",
                                      "--require-baseline"])
    assert DIFF.main() != 0
