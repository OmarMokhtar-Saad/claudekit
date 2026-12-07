"""Behavioral tests for the widened PathGuard protected-file coverage."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from claudekit.security.path_guard import PathGuard  # noqa: E402

BLOCKED = [
    ".env.staging", ".envrc", ".npmrc", ".pypirc", ".netrc",
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "home/.ssh/id_rsa",
    ".kube/config", "a/.kube/config", ".aws/config", ".aws/config/x",
    "a/b/.Git/config", ".ENV", "sub/.KUBE/config", ".git/hooks/pre-commit",
    "x/.github/workflows/ci.yml", ".claude/settings.json",
    ".claude/settings.local.json", ".env.example/secret", ".ENV.Staging",
]

ALLOWED = [
    ".env.example", ".env.sample", ".env.template", ".env.dist",
    "my.envelope.txt", ".environment", "src/app.py", "docs/kube.md",
]


@pytest.fixture
def root(tmp_path):
    return tmp_path


@pytest.mark.parametrize("rel", BLOCKED)
def test_blocked(root, rel):
    ok, reason = PathGuard(str(root)).validate_path(str(root / rel))
    assert not ok, rel


@pytest.mark.parametrize("rel", ALLOWED)
def test_allowed(root, rel):
    ok, reason = PathGuard(str(root)).validate_path(str(root / rel))
    assert ok, (rel, reason)


def test_root_under_kube_parent_is_not_blocked(tmp_path):
    base = tmp_path / ".kube" / "proj"
    base.mkdir(parents=True)
    ok, reason = PathGuard(str(base)).validate_path(str(base / "main.py"))
    assert ok, reason


def test_extra_protected_still_honoured_and_case_insensitive(root):
    guard = PathGuard(str(root), extra_protected={"Secrets.TXT"})
    assert not guard.validate_path(str(root / "secrets.txt"))[0]
    assert not guard.validate_path(str(root / "d" / "SECRETS.txt"))[0]
    assert guard.validate_path(str(root / "other.txt"))[0]
