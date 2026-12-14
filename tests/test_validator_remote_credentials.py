"""Git remote URLs with embedded credentials are refused (denylist speed bump, not a sandbox).

A token in a remote URL lands in .git/config, shell history and process lists. The guard
refuses a command that names a remote-capable git subcommand and carries `://user:pw@` or a
known token prefix as the user. The refusal must never repeat the secret.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from claudekit.security.command_validator import CommandValidator, credential_url_violation

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / ".claude" / "hooks" / "command-guard.sh"
PW = "s3cr3tPW"
TOKEN = "ghp_" + "0" * 36
SAFE = CommandValidator()
UNSAFE = CommandValidator(safe_mode=False)

URLS = [
    f"https://user:{PW}@github.com/o/r.git",
    f"https://x-access-token:{TOKEN}@github.com/o/r.git",
    f"https://{TOKEN}@github.com/o/r.git",
    "https://glpat-" + "a" * 20 + "@gitlab.com/o/r.git",
]
CMDS = [
    "git remote add origin {u}",
    "git remote set-url origin {u}",
    "git push {u} main",
    "git pull {u}",
    "git fetch {u}",
    "git clone {u}",
    "git ls-remote {u}",
    "git config remote.origin.url {u}",
    "git -C d remote add o {u}",
    "git -c k=v push {u}",
    "/usr/bin/git push {u}",
    "cd x && git push {u}",
    'git push "{u}" main',
    'bash -c "git push {u}"',
]


@pytest.mark.parametrize("validator", [SAFE, UNSAFE], ids=["safe", "unsafe"])
@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("cmd", CMDS)
def test_credential_url_is_refused(validator, url, cmd):
    ok, reason = validator.validate(cmd.format(u=url))
    assert not ok
    assert "credentials" in reason
    assert PW not in reason and TOKEN not in reason


@pytest.mark.parametrize("validator", [SAFE, UNSAFE], ids=["safe", "unsafe"])
@pytest.mark.parametrize("cmd", [
    "git remote add origin https://github.com/o/r.git",
    "git remote add origin git@github.com:o/r.git",
    "git push ssh://git@host/r main",
    "git clone https://host:8080/o/r.git",
    f'git commit -m "see https://u:{PW}@x"',
    f"echo https://u:{PW}@x",
])
def test_clean_or_non_remote_command_passes(validator, cmd):
    ok, reason = validator.validate(cmd)
    assert ok, reason


def test_loose_match_is_documented():
    # Deliberately loose: the piece only needs the word git, a subcommand word and the URL.
    assert not SAFE.validate(f"git log --grep push https://u:{PW}@x")[0]
    # Quotes are not parsed: the `;` splits the pieces, so the URL piece has no git word.
    assert SAFE.validate(f'git commit -m "a; git push" https://u:{PW}@x')[0]


def test_cli_stderr_never_echoes_the_secret():
    cmd = f"git remote add origin https://user:{PW}@h/r"
    proc = subprocess.run([sys.executable, "-m", "claudekit.security", "check-command", cmd],
                          capture_output=True, text=True, cwd=REPO,
                          env=dict(os.environ, PYTHONPATH=str(REPO / "src")))
    assert proc.returncode == 2
    assert proc.stderr.strip()
    assert PW not in proc.stderr and PW not in proc.stdout


def run_hook(tmp_path, command):
    shim_dir = tmp_path / "bin"
    shim_dir.mkdir(exist_ok=True)
    shim = shim_dir / "claudekit"
    shim.write_text(f'#!/bin/sh\nPYTHONPATH="{REPO}/src" exec {sys.executable} '
                    '-m claudekit.security "$@"\n')
    shim.chmod(0o755)
    log = tmp_path / "hooks.log"
    env = dict(os.environ, PATH=f"{shim_dir}{os.pathsep}{os.environ['PATH']}",
               ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=str(REPO), LOG_FILE=str(log))
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    proc = subprocess.run(["bash", str(HOOK)], input=payload, env=env,
                          capture_output=True, text=True)
    return proc, (log.read_text() if log.exists() else "")


def test_hook_blocks_credential_url_and_passes_clean_one(tmp_path):
    bad, log = run_hook(tmp_path, f"git remote add origin https://user:{PW}@h/r.git")
    assert bad.returncode == 2
    assert "credentials" in bad.stderr
    assert PW not in bad.stderr + bad.stdout + log
    good, _ = run_hook(tmp_path, "git remote add origin https://h/r.git")
    assert good.returncode == 0, good.stderr


@pytest.mark.parametrize("make", [
    lambda n: "git remote add " + "https://a:b@h " * n,
    lambda n: "://" * n,
    lambda n: "git push " + "a:" * n + "@",
    lambda n: "git push " * n,
])
def test_linear_time(make):
    # Times the new check alone: the rest of validate() is already super-linear on
    # `"git push " * n` on main, which made the whole-validator timing flaky on CI.
    def best(n):
        text, runs = make(n), []
        for _ in range(3):
            t = time.process_time()
            credential_url_violation(text)
            runs.append(time.process_time() - t)
        return min(runs)
    small, big = best(500), best(2000)
    assert big < 0.02 or big < 9 * small, (small, big)
