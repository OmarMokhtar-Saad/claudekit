"""Reference-presence checks for the P8 failure classifier wiring.

These are structural: they prove the prompts MENTION the script and that the flags they use
exist. They do NOT prove an agent obeys them (the consultation is prompt-enforced).
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".claude" / "operations" / "scripts" / "failure-classify.py"
PROMPTS = [
    ".claude/agents/build-error-resolver.md",
    ".claude/commands/build-fix.md",
    ".claude/skills/autonomous-loop/SKILL.md",
    ".claude/agents/loop-operator.md",
    ".claude/commands/loop-start.md",
    ".claude/skills/systematic-debugging/SKILL.md",
]
ENV = {**os.environ, "ECC_HOOK_PROFILE": "standard"}


def run(*args, stdin=""):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin, capture_output=True, text=True, timeout=20, env=ENV,
    )


@pytest.mark.parametrize("rel", PROMPTS)
def test_prompt_references_script(rel):
    assert "failure-classify.py" in (REPO / rel).read_text()


def test_script_exists_and_accepts_documented_flags():
    assert SCRIPT.is_file()
    helptext = run("--help").stdout
    for flag in ("--file", "--status", "--exit-code"):
        assert flag in helptext


def test_exit_code_contract_end_to_end(tmp_path):
    f = tmp_path / "out.txt"
    f.write_text("bash: nonexistent-tool-xyz: command not found\n")
    r = run("--file", str(f), "--status", "127", "--exit-code")
    assert r.returncode == 3
    assert '"non_product"' in r.stdout
    f.write_text("E   assert 1 == 2\nAssertionError\n")
    assert run("--file", str(f), "--exit-code").returncode == 0
