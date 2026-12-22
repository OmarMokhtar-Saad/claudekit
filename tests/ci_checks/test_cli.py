"""The `ci-checks.py` script: keep going, summary lines and exit codes."""

from __future__ import annotations

import dataclasses
import io
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ci_checks.helpers.loader import SCRIPTS, load_script, make_root

WORKER_RE = re.compile(r"^(FAILED|ERROR) (\S+)")
PINS = "ruff==0.16.5\nmypy==2.5.0\n"


@pytest.fixture
def cli(monkeypatch):
    return load_script(monkeypatch, "ci-checks")


def stub_checks(cli, spec):
    return [cli.Check(name, name, "argv", argv=("stub", name)) for name in spec]


INVOKE_OPTS = {"tools", "output", "versions", "checks"}


def invoke(cli, tmp_path, spec, *args, **opts):
    """Run main() on stubs; ids in opts["tools"] are marked as needing that tool."""
    assert set(opts) <= INVOKE_OPTS, f"unknown invoke option: {set(opts) - INVOKE_OPTS}"
    tools, output = opts.get("tools", ()), opts.get("output", "line")
    versions, checks = opts.get("versions"), opts.get("checks")
    root = make_root(tmp_path, {"scripts/ci-tool-pins.txt": PINS})
    if checks is None:
        checks = [
            dataclasses.replace(check, tool=dict(tools).get(check.id))
            for check in stub_checks(cli, spec)
        ]
    seen = []

    def run(argv, cwd, env, timeout):
        seen.append((tuple(argv), env))
        if argv[-1] == "--version":
            return (0, (versions or {}).get(argv[2], f"{argv[2]} 0.0"))
        return (spec[argv[-1]], output)

    out = io.StringIO()
    host = cli.Host(run, lambda name: "/bin/x", out)
    code = cli.main(list(args), host, checks=checks, root=root)
    return code, out.getvalue(), seen


def failed(text):
    return [m.group(2) for m in map(WORKER_RE.match, text.splitlines()) if m]


def test_all_green_exits_zero(cli, tmp_path):
    code, text, _ = invoke(cli, tmp_path, {"a": 0, "b": 0})
    assert code == 0
    assert "checks: 2 passed, 0 failed, 0 fault" in text
    assert failed(text) == []


def test_a_red_check_does_not_hide_the_others(cli, tmp_path):
    code, text, seen = invoke(cli, tmp_path, {"a": 1, "b": 0})
    assert code == 1
    assert [argv[-1] for argv, _ in seen] == ["a", "b"]
    assert "checks: 1 passed, 1 failed, 0 fault" in text


def test_two_failures_are_both_named(cli, tmp_path):
    code, text, _ = invoke(cli, tmp_path, {"a": 1, "b": 0, "c": 2})
    assert code == 1
    assert failed(text) == ["checks:a", "checks:c"]


def test_tool_output_lines_never_start_at_column_zero(cli, tmp_path):
    noise = "FAILED tests/x.py::t\nok\rERROR tests/y.py::t\fFAILED z"
    code, text, _ = invoke(cli, tmp_path, {"a": 0}, output=noise)
    assert code == 0
    assert failed(text) == []
    assert "  FAILED tests/x.py::t\n" in text


def test_unknown_only_id_exits_two(cli, tmp_path, capsys):
    code, text, seen = invoke(cli, tmp_path, {"a": 0}, "--only", "a", "nope")
    assert (code, text, seen) == (2, "", [])
    assert "unknown check id: nope" in capsys.readouterr().err


def test_only_accepts_the_checks_prefix(cli, tmp_path):
    spec = {"a": 0, "b": 0, "c": 0}
    code, _, seen = invoke(cli, tmp_path, spec, "--only", "checks:c", "a")
    assert code == 0
    assert [argv[-1] for argv, _ in seen] == ["a", "c"]


def test_timeout_is_a_red_failure(cli, tmp_path):
    argv = (sys.executable, "-c", "import time; print('start', flush=True); time.sleep(30)")
    slow = cli.Check("slow", "slow", "argv", argv=argv)
    root = make_root(tmp_path, {})
    out = io.StringIO()
    code = cli.main(
        ["--timeout", "1"], cli.Host(cli.run_process, lambda name: None, out),
        checks=[slow], root=root,
    )
    assert code == 1
    assert "timed out after 1s" in out.getvalue()
    assert failed(out.getvalue()) == ["checks:slow"]


def test_a_crashing_check_is_a_red_failure(cli, tmp_path):
    def boom(root):
        raise RuntimeError("boom\nFAILED fake")

    checks = [cli.Check("g", "g", "guard", guard=boom)]
    code, text, _ = invoke(cli, tmp_path, {}, checks=checks)
    assert code == 1
    assert failed(text) == ["checks:g"]
    assert "  RuntimeError: boom\n" in text


def test_tool_fault_exits_three_and_is_not_named_failed(cli, tmp_path):
    code, text, seen = invoke(cli, tmp_path, {"ruff": 0}, tools={"ruff": "ruff"})
    assert code == 3
    assert "FAULT checks:ruff: ruff is the wrong version" in text
    assert failed(text) == []
    assert all(argv[-1] == "--version" for argv, _ in seen)


def test_red_plus_fault_exits_three_and_still_names_the_red(cli, tmp_path):
    code, text, _ = invoke(cli, tmp_path, {"ruff": 0, "b": 1}, tools={"ruff": "ruff"})
    assert code == 3
    assert failed(text) == ["checks:b"]


def test_fault_does_not_stop_other_checks(cli, tmp_path):
    spec = {"ruff": 0, "mypy": 0, "b": 0}
    tools = {"ruff": "ruff", "mypy": "mypy"}
    versions = {"mypy": "mypy 2.5.0"}
    code, text, _ = invoke(cli, tmp_path, spec, tools=tools, versions=versions)
    assert code == 3
    assert "== checks:mypy ==" in text and "== checks:b ==" in text
    assert "checks: 2 passed, 0 failed, 1 fault" in text


def test_unreadable_pins_fault_only_the_tool_checks(cli, tmp_path):
    checks = [cli.Check("ruff", "ruff", "argv", argv=("stub", "ruff"), tool="ruff")]
    checks += stub_checks(cli, {"b": 0})
    out = io.StringIO()
    code = cli.main(
        [], cli.Host(lambda argv, cwd, env, timeout: (0, ""), lambda name: None, out),
        checks=checks, root=make_root(tmp_path, {}),
    )
    assert code == 3
    assert "FAULT checks:ruff: " in out.getvalue()
    assert "== checks:b ==" in out.getvalue()


@pytest.mark.parametrize("found, want", [("ruff 0.16.5", 0), ("ruff 0.1.0", 3)])
def test_preflight_exit_codes(cli, tmp_path, found, want):
    code, _, seen = invoke(
        cli, tmp_path, {"ruff": 1}, "--preflight",
        tools={"ruff": "ruff"}, versions={"ruff": found, "mypy": "mypy 2.5.0"},
    )
    assert code == want
    assert all(argv[-1] == "--version" for argv, _ in seen)


def test_prompt_lint_env_is_passed_to_run(cli, tmp_path):
    check = cli.Check("p", "p", "argv", argv=("stub", "p"), env=(("PYTHONPATH", "src"),))
    code, _, seen = invoke(cli, tmp_path, {"p": 0}, checks=[check])
    assert code == 0
    assert seen[0][1]["PYTHONPATH"] == "src"
    assert "PATH" in seen[0][1]


def test_script_runs_as_a_script_list_and_unknown_only():
    script = [sys.executable, "-B", str(SCRIPTS / "ci-checks.py")]
    cwd = str(Path(SCRIPTS).parent)
    listed = subprocess.run(script + ["--list"], cwd=cwd, capture_output=True, text=True)
    ids = listed.stdout.splitlines()
    assert listed.returncode == 0
    assert len(ids) == 20 and all(i.startswith("checks:") for i in ids)
    bad = subprocess.run(
        script + ["--only", "no-such"], cwd=cwd, capture_output=True, text=True
    )
    assert (bad.returncode, bad.stdout) == (2, "")
    assert "no-such" in bad.stderr
