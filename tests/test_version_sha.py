"""`ck --version` names the commit, so two installs of one version differ."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from claudekit import _version
from claudekit.cli import main as cli

REPO = Path(__file__).resolve().parents[1]
SHA = "0123456789abcdef0123456789abcdef01234567"


class _Dist:
    def __init__(self, raw):
        self.raw = raw

    def read_text(self, name):
        assert name == "direct_url.json"
        return self.raw


def _fake_install(monkeypatch, source, raw):
    monkeypatch.setattr(_version, "source_version", lambda: source)
    monkeypatch.setattr(_version, "resolve_version", lambda: "9.9.9")
    monkeypatch.setattr(_version.metadata, "distribution", lambda name: _Dist(raw))


def test_checkout_adds_the_git_sha(monkeypatch):
    _fake_install(monkeypatch, "9.9.9", None)
    monkeypatch.setattr(
        _version.subprocess, "run",
        lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "abc1234\n", ""))
    assert _version.version_with_sha() == "9.9.9 (abc1234)"


@pytest.mark.parametrize("error", [
    OSError("no git"),
    subprocess.CalledProcessError(128, "git"),
    subprocess.TimeoutExpired("git", 2),
])
def test_git_error_gives_the_plain_version(monkeypatch, error):
    def fail(argv, **kw):
        raise error

    _fake_install(monkeypatch, "9.9.9", None)
    monkeypatch.setattr(_version.subprocess, "run", fail)
    assert _version.version_with_sha() == "9.9.9"


@pytest.mark.parametrize("data", [
    {"url": "https://example.invalid/r", "vcs_info": {"commit_id": SHA}},
    {"url": "file:///tmp/src-%s" % SHA, "dir_info": {}},
])
def test_installed_copy_reads_direct_url(monkeypatch, data):
    _fake_install(monkeypatch, None, json.dumps(data))
    assert _version.version_with_sha() == "9.9.9 (%s)" % SHA[:7]


@pytest.mark.parametrize("raw", [
    None, "not json", "[]", '{"url": "file:///tmp/claudekit"}',
    '{"url": "https://example.invalid/src-%s"}' % SHA,
])
def test_installed_copy_without_a_sha_is_plain(monkeypatch, raw):
    _fake_install(monkeypatch, None, raw)
    assert _version.version_with_sha() == "9.9.9"


def test_cli_version_from_the_checkout_shows_head():
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"))
    head = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
        capture_output=True, text=True, check=True, timeout=30).stdout.strip()
    proc = subprocess.run(
        [sys.executable, "-m", "claudekit.cli.main", "--version"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    found = re.fullmatch(r"claudekit \S+ \(([0-9a-f]{7,})\)", proc.stdout.strip())
    assert found, proc.stdout
    assert found.group(1) == head


def test_other_commands_never_compute_the_sha(monkeypatch):
    calls = []

    def boom():
        calls.append(1)
        raise AssertionError("version_with_sha ran")

    monkeypatch.setattr(_version, "version_with_sha", boom)
    monkeypatch.setattr(sys, "argv", ["ck", "queue", "--help"])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 0
    assert calls == []


def test_version_action_without_the_module_prints_plain(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "claudekit._version", None)
    monkeypatch.setattr(sys, "argv", ["ck", "--version"])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 0
    assert capsys.readouterr().out == "claudekit %s\n" % cli.__version__
