"""Tests for the ``scan-entropy`` subcommand."""
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _entropy_hook_helpers import REPO, random_value  # noqa: E402

sys.path.insert(0, str(REPO / "src"))
from claudekit.security import cli as security_cli  # noqa: E402

VALUE = random_value()


def _diff(*paths):
    out = ""
    for i, p in enumerate(paths, start=1):
        out += (f"diff --git a/{p} b/{p}\n--- a/{p}\n+++ b/{p}\n"
                f"@@ -0,0 +{i},1 @@\n+client_secret: {VALUE}\n")
    return out


def _run(monkeypatch, capsys, text, root):
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))
    rc = security_cli.main(["scan-entropy", "--root", str(root)])
    return rc, capsys.readouterr()


def test_one_finding(monkeypatch, capsys, tmp_path):
    rc, cap = _run(monkeypatch, capsys, _diff("a.yaml"), tmp_path)
    assert rc == 0
    lines = cap.out.splitlines()
    assert len(lines) == 1 and lines[0].startswith("entropy-advisory: a.yaml:1 name=client_secret")
    assert VALUE not in cap.out + cap.err


def test_empty_and_garbage_fail_open(monkeypatch, capsys, tmp_path):
    for text in ("", "\x00garbage\n@@ nope\n+++ \n"):
        rc, cap = _run(monkeypatch, capsys, text, tmp_path)
        assert rc == 0 and cap.out == ""


def test_cap_line(monkeypatch, capsys, tmp_path):
    rc, cap = _run(monkeypatch, capsys, _diff(*[f"f{i}.yaml" for i in range(25)]), tmp_path)
    lines = cap.out.splitlines()
    assert rc == 0 and len(lines) == 21
    assert all(ln.startswith("entropy-advisory: f") for ln in lines[:20])
    assert lines[-1] == "entropy-advisory: 5 more not shown"


def test_control_chars_in_path(monkeypatch, capsys, tmp_path):
    rc, cap = _run(monkeypatch, capsys, _diff("a\x1b[1m\rb.yaml"), tmp_path)
    assert rc == 0 and "\x1b" not in cap.out and "\r" not in cap.out and "a?[1m?b.yaml" in cap.out


def test_unknown_subcommand_unchanged(capsys):
    assert security_cli.main(["nope"]) == 2
    assert "unknown subcommand: nope" in capsys.readouterr().err


def test_vendored_name_runs(tmp_path):
    vendor = tmp_path / "vendor"
    shutil.copytree(REPO / "src" / "claudekit" / "security", vendor / "claudekit_security")
    env = dict(os.environ, PYTHONPATH=str(vendor))
    r = subprocess.run(
        [sys.executable, "-m", "claudekit_security", "scan-entropy", "--root", str(tmp_path)],
        input=_diff("a.yaml"), env=env, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0 and "entropy-advisory: a.yaml:1" in r.stdout


def test_hook_mentions_vendored_rung():
    text = (REPO / ".claude" / "hooks" / "pre-commit.sh").read_text()
    assert "claudekit_security" in text and "vendor/claudekit_security/cli.py" in text


def test_non_utf8_diff_still_scanned(monkeypatch, capsys, tmp_path):
    """Old behaviour: UnicodeDecodeError was swallowed and nothing was printed."""
    raw = (b"diff --git a/a.yaml b/a.yaml\n--- a/a.yaml\n+++ b/a.yaml\n@@ -0,0 +1,2 @@\n+caf\xe9\n"
           + f"+client_secret: {VALUE}\n".encode())
    stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8", errors="strict")
    monkeypatch.setattr(sys, "stdin", stdin)
    rc = security_cli.main(["scan-entropy", "--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0 and out.startswith("entropy-advisory: a.yaml:2 name=client_secret")


def test_scan_failure_is_reported_on_stdout(monkeypatch, capsys, tmp_path):
    """Old behaviour: any exception was swallowed silently, so a failed scan looked clean."""
    def boom(*_a, **_k):
        raise ValueError(VALUE)
    monkeypatch.setattr(security_cli, "scan_diff", boom)
    rc, cap = _run(monkeypatch, capsys, _diff("a.yaml"), tmp_path)
    assert rc == 0 and cap.out.startswith("entropy-advisory: scan aborted (ValueError)")
    assert VALUE not in cap.out + cap.err
