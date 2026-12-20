"""The forced-command entry: in-process fault handling plus one real subprocess."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, Tuple

import pytest

from claudekit.cli.queue import runner as cli
from claudekit.queue import runner_config
from claudekit.queue.runner import Runner
from queue_flow.helpers.runner_fakes import BATCH, NONCE, SHA

SRC = str(Path(__file__).resolve().parents[2] / "src")


def write_config(tmp_path: Path) -> Tuple[Path, Path]:
    root = tmp_path / "root"
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"repo_dir": str(tmp_path / "repo"), "worktree_parent": str(tmp_path / "wt"),
                               "root": str(root)}), encoding="utf-8")
    return cfg, root


@pytest.fixture(autouse=True)
def _private_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing or broken config logs under the default root in HOME: keep it out of the real home."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def run_entry(cmd: str, cfg: Path) -> int:
    return cli.entry({"SSH_ORIGINAL_COMMAND": cmd}, str(cfg))


def test_status_one_json_line(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    cfg, _ = write_config(tmp_path)
    assert run_entry(f"status {BATCH}", cfg) == 0
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and json.loads(out)["suite"] is None


def test_hostile_env_exit_2_and_logged(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    cfg, root = write_config(tmp_path)
    payload = f"start {BATCH} {SHA} {NONCE}; touch PWNED\x1b[31m"
    assert run_entry(payload, cfg) == 2
    cap = capsys.readouterr()
    assert cap.err.count("\n") == 1 and "PWNED" not in cap.err
    lines = [json.loads(x) for x in (root / "runner.log").read_text(encoding="utf-8").splitlines()]
    assert lines[0]["level"] == "reject" and "\x1b" not in json.dumps(lines[0], ensure_ascii=False)


def test_lone_surrogate_is_bad_chars(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    cfg, _ = write_config(tmp_path)
    assert run_entry(os.fsdecode(b"start \xff"), cfg) == 2
    err = capsys.readouterr().err
    assert "bad_chars" in err and "Traceback" not in err


def test_handle_raising_is_one_line_exit_4(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture) -> None:
    cfg, _ = write_config(tmp_path)

    def boom(self: Runner, cmd: object) -> None:
        raise RuntimeError("secret-xyz")

    monkeypatch.setattr(Runner, "handle", boom)
    assert run_entry(f"status {BATCH}", cfg) == 4
    err = capsys.readouterr().err
    assert err == "ck queue runner: fault (RuntimeError)\n"
    assert "secret-xyz" not in err and "Traceback" not in err


def test_config_oserror_is_exit_4(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                  capsys: pytest.CaptureFixture) -> None:
    cfg, _ = write_config(tmp_path)

    def boom(path: object) -> None:
        raise OSError("secret-xyz /etc/shadow")

    monkeypatch.setattr(runner_config, "load", boom)
    assert run_entry(f"status {BATCH}", cfg) == 4
    err = capsys.readouterr().err
    assert err == "ck queue runner: fault (OSError)\n"


def test_missing_config_exit_4(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert run_entry(f"status {BATCH}", tmp_path / "none.json") == 4
    assert json.loads(capsys.readouterr().out)["error"] == "config"


def test_hostile_env_missing_config_still_2(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert run_entry("rm -rf /", tmp_path / "none.json") == 2
    assert (tmp_path / "home/.claude/queue-runner/runner.log").is_file()


def _subprocess(tmp_path: Path, cfg: Path, cmd: str) -> "subprocess.CompletedProcess[str]":
    env: Dict[str, str] = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "PYTHONPATH": SRC,
                           "SSH_ORIGINAL_COMMAND": cmd}
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", "runner", "--config", str(cfg)],
                          env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60)


def test_subprocess_injection_and_status(tmp_path: Path) -> None:
    cfg, _ = write_config(tmp_path)
    bad = _subprocess(tmp_path, cfg, f"start {BATCH} {SHA} {NONCE}; touch PWNED")
    assert bad.returncode == 2 and not (tmp_path / "PWNED").exists()
    good = _subprocess(tmp_path, cfg, f"status {BATCH}")
    assert good.returncode == 0 and json.loads(good.stdout)["suite"] is None
