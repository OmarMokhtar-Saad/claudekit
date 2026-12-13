"""Regression tests for the second guard-hardening round (plan-security-guard-hardening).

Denylist speed bump, not a sandbox: these pin the forms that were found allowed
by running them, and the nearby forms that must stay allowed.
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from claudekit.security.command_validator import DANGEROUS_PATTERNS, CommandValidator

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / ".claude" / "hooks" / "command-guard.sh"

BLOCKED = [
    ("echo x >| /etc/passwd", "clobber redirect into a system dir"),
    ("echo x >| /dev/sda", "clobber redirect to a device file"),
    ("find . -execdir rm {} +", "find -exec/-execdir"),
    ("find . -fprint /tmp/x", "find -fprint"),
    ("git checkout -f main", "checkout/switch -f"),
    ("git switch --discard-changes x", "checkout/switch -f"),
    ("git switch -f x", "checkout/switch -f"),
    ('git rebase -x "sh" main', "git rebase -x"),
    ("git rebase --exec=ls main", "git rebase -x"),
    ("git rebase -ix ls", "git rebase -x"),
    ('git submodule foreach "rm -rf x"', "git submodule foreach"),
    ("git diff --ext-diff", "git --ext-diff"),
    ("git -c core.pager=sh log", "git -c sets"),
    ("git -c alias.x=!sh x", "git -c sets"),
    ("git -c Core.Editor=vi commit", "git -c sets"),
    ("git -c filter.lfs.clean=x add .", "git -c sets"),
    ('git config alias.x "!sh"', "git config sets"),
    ("git config --global core.hooksPath /tmp/h", "git config sets"),
    ("git config core.sshCommand x", "git config sets"),
    ('git config "core.hooksPath" /tmp/h', "git config sets"),
    # accepted false positives (documented): a risky key as a value / a log flag
    ("git config user.name core.pager", "git config sets"),
    ("git log -c core.pager", "git -c sets"),
    ("docker run -v /etc:/e alpine", "docker run privileged"),
    ("docker run -v=/usr:/u alpine", "docker run privileged"),
    ("docker run --volume /root:/r alpine", "docker run privileged"),
    ("docker run --mount type=bind,source=/etc,target=/e alpine", "docker run privileged"),
    ("docker run --pid=host alpine", "docker run privileged"),
]

ALLOWED = [
    "echo x > /dev/null",
    "echo x >| out.txt",
    "find . -name x",
    "find . -print",
    "git checkout -b feature",
    "git switch -c fix-f",
    "git checkout main",
    "git checkout feat-f",
    "git -c user.name=x commit -m m",
    "git -c core.quotepath=false status",
    "git config user.name x",
    "git config --get alias.x",
    "git config --get core.editor",
    "git config --get-regexp pager",
    "git config --list",
    "git config -l",
    "git config --unset alias.x",
    "git rebase main",
    "git rebase -X theirs main",
    "git rebase --continue",
    "git submodule update --init",
    "git diff",
    "git diff --stat",
    "docker run -v $(pwd):/w alpine",
    "docker run -v /home/u/p:/w alpine",
    "docker run --mount type=bind,source=/home/u/p,target=/w alpine",
    "docker run -v /etcetera:/x alpine",
    "git push --force-with-lease origin main",
]


@pytest.mark.parametrize(("command", "label"), BLOCKED)
def test_blocked(command, label):
    ok, reason = CommandValidator().validate(command)
    assert ok is False, command
    assert label in reason, reason


@pytest.mark.parametrize("command", ALLOWED)
def test_allowed_sibling(command):
    ok, reason = CommandValidator().validate(command)
    assert ok is True, f"{command}: {reason}"


def test_find_exec_boundary_documented():
    """The bound is a speed-bump trade-off: >500 chars between `find` and `-exec` passes the row."""
    far = "find " + "a" * 600 + " -exec rm {} +"
    assert not any(re.search(p, far) and "exec" in lab for p, lab in DANGEROUS_PATTERNS)


# Keyword-repeating inputs: a row that is quadratic on its own keyword would take
# many seconds at these sizes. Calibration (near-match) inputs prove the keyword
# is reached, so a row cannot pass merely by never getting there.
ADVERSARIAL = [
    "git " * 20000 + "checkout -f",
    "git " * 20000 + "config ",
    "git " * 20000 + "rebase ",
    "git " * 20000 + "submodule ",
    "git " + "checkout " * 20000,
    "git " + "rebase " * 20000,
    "git " + "submodule " * 20000,
    "git " + "config " * 20000,
    "git config " + "a " * 50000,
    "git " + "-c a " * 20000,
    "find " * 20000,
    "find . " + "-x " * 30000,
    "docker " * 20000 + "run",
    "docker run " * 20000,
    "docker run " + "--mount " * 20000,
    "docker run " + "-v /home " * 20000,
]
NEAR_MATCH = [
    "git checkout " + "a " * 20000,
    "git rebase " + "a " * 20000,
    "git submodule " + "a " * 20000,
    "git config " + "a " * 20000,
    "docker run " + "a " * 20000,
    "find . " + "a " * 20000,
]


@pytest.mark.serial
@pytest.mark.parametrize("text", ADVERSARIAL + NEAR_MATCH)
def test_no_super_linear_backtracking(text):
    start = time.monotonic()
    for pattern, _ in DANGEROUS_PATTERNS[-12:]:
        re.search(pattern, text)
    assert time.monotonic() - start < 2.0 * 12


def _hook(command, tmp_path):
    shim = tmp_path / "bin"
    shim.mkdir()
    exe = shim / "claudekit"
    exe.write_text(
        f'#!/bin/sh\nPYTHONPATH="{REPO / "src"}" exec "{sys.executable}" -m claudekit.cli.main "$@"\n',
        encoding="utf-8",
    )
    exe.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{shim}{os.pathsep}{env['PATH']}"
    env["ECC_HOOK_PROFILE"] = "standard"
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    proc = subprocess.run(["bash", str(HOOK)], input=payload, env=env,
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def test_hook_blocks_submodule_foreach_end_to_end(tmp_path):
    rc, out = _hook("git submodule foreach 'echo x'", tmp_path)
    assert rc == 2, out
    assert "git submodule foreach runs commands" in out


def test_hook_allows_submodule_update(tmp_path):
    rc, out = _hook("git submodule update --init", tmp_path)
    assert rc == 0, out
