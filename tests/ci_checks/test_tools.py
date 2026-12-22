from __future__ import annotations

import pytest

from ci_checks.helpers.loader import SCRIPTS, load_script, make_root

PINS = "# pins\nruff==0.16.5\nmypy==2.5.0\n"


@pytest.fixture
def tools(monkeypatch):
    return load_script(monkeypatch, "ci_checks_tools")


def fake_run(replies, calls=None):
    """replies: tool name -> (exit code, output)."""
    def run(argv):
        if calls is not None:
            calls.append(list(argv))
        return replies[argv[2]]
    return run


def pins_root(tmp_path, text=PINS):
    return make_root(tmp_path, {"scripts/ci-tool-pins.txt": text})


def test_read_pins_parses_both_pins(tools):
    pins = tools.read_pins(SCRIPTS / "ci-tool-pins.txt")
    assert pins == {"ruff": "0.16.5", "mypy": "2.5.0"}


def test_read_pins_rejects_a_range_line(tools, tmp_path):
    root = pins_root(tmp_path, "ruff>=0.16.5\n")
    with pytest.raises(tools.PinError):
        tools.read_pins(root / "scripts/ci-tool-pins.txt")


def test_matching_version_has_no_problem(tools):
    calls = []
    run = fake_run({"mypy": (0, "mypy 2.5.0 (compiled: yes)\n")}, calls)
    assert tools.tool_problem("/venv/python", "mypy", "2.5.0", run) is None
    assert calls == [["/venv/python", "-m", "mypy", "--version"]]


def test_older_ruff_is_reported_with_the_pip_command(tools):
    run = fake_run({"ruff": (0, "ruff 0.15.6\n")})
    problem = tools.tool_problem("/venv/python", "ruff", "0.16.5", run)
    assert "0.15.6" in problem and "0.16.5" in problem
    assert problem.endswith("run: /venv/python -m pip install -r scripts/ci-tool-pins.txt")


def test_missing_mypy_is_reported_not_skipped(tools):
    run = fake_run({"mypy": (1, "/venv/python: No module named mypy\n")})
    problem = tools.tool_problem("/venv/python", "mypy", "2.5.0", run)
    assert "mypy is missing" in problem
    assert "\n" not in problem


def test_prefix_version_is_not_a_match(tools):
    run = fake_run({"ruff": (0, "ruff 0.16.50\n")})
    assert tools.tool_problem("/venv/python", "ruff", "0.16.5", run) is not None


def test_missing_shellcheck_is_reported(tools):
    assert "brew install shellcheck" in tools.shell_problem(lambda name: None)
    assert tools.shell_problem(lambda name: "/usr/bin/shellcheck") is None


def test_preflight_collects_all_faults(tools, tmp_path):
    run = fake_run({"ruff": (0, "ruff 0.15.6\n"), "mypy": (1, "No module named mypy\n")})
    faults = tools.preflight(pins_root(tmp_path), "/venv/python", run, lambda name: None)
    assert [f.check_id for f in faults] == [
        "ruff", "mypy", "shellcheck-install", "shellcheck-hooks"]


@pytest.mark.parametrize("text, error", [
    ("ruff>=0.16.5\n", "PinError"),
    ("ruff==0.16.5\n", "PinError"),
    (None, "OSError"),
])
def test_preflight_raises_on_bad_pins(tools, tmp_path, text, error):
    root = make_root(tmp_path, {}) if text is None else pins_root(tmp_path, text)
    expected = OSError if error == "OSError" else tools.PinError
    run = fake_run({"ruff": (0, "ruff 0.16.5\n"), "mypy": (0, "mypy 2.5.0\n")})
    with pytest.raises(expected):
        tools.preflight(root, "/venv/python", run, lambda name: "/bin/shellcheck")
