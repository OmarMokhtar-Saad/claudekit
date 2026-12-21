"""The `ci-checks.py` exit codes for a red guard and a usage error."""

from __future__ import annotations

import io

import pytest

from ci_checks.helpers.loader import load_script, make_root


@pytest.fixture
def cli(monkeypatch):
    return load_script(monkeypatch, "ci-checks")


def call(cli, tmp_path, argv, checks):
    out = io.StringIO()
    host = cli.Host(lambda argv, cwd, env, timeout: (0, ""), lambda name: None, out)
    code = cli.main(argv, host, checks=checks, root=make_root(tmp_path, {}))
    return code, out.getvalue()


def test_a_guard_that_finds_problems_is_a_red_check(cli, tmp_path):
    guard = cli.Check("g", "g", "guard", guard=lambda root: ["pin missing in x.yml"])
    code, text = call(cli, tmp_path, [], [guard])
    assert code == 1, text
    assert "pin missing in x.yml" in text and "FAILED checks:g" in text


def test_an_unknown_flag_is_a_usage_error_not_green(cli, tmp_path, capsys):
    code, _ = call(cli, tmp_path, ["--no-such-flag"], [])
    assert code == 2
    assert "unrecognized arguments" in capsys.readouterr().err
