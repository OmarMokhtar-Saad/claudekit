"""dod-stop-gate credits a test run only when a segment's command word is the runner."""
import pytest
from _dod_stop_fixtures import HOOKS, bash, edit, load_hook, result, run_hook, write_transcript


def _rc(tmp_path, command):
    path = write_transcript(tmp_path, [edit(), bash(command, "b1"), result("b1")])
    return run_hook({"transcript_path": path}, profile="standard")[0]


NOT_A_RUN = [
    "pip install pytest",
    "grep -rn pytest .",
    "echo pytest",
    "git commit -m 'ran pytest'",
    "pytest | tail -5",
    "pytest -q 2>&1 | tee out.txt",
]
A_RUN = [
    "pytest",
    "python3 -m pytest tests/ -q",
    "cd sub && pytest",
    "FOO=1 pytest -x",
    "sudo -E pytest",
    "uv run pytest",
    "(pytest)",
    "pytest tests/ -q 2>&1",
    "set -o pipefail; pytest | tail",
]


@pytest.mark.parametrize("command", NOT_A_RUN)
def test_non_runner_or_piped_command_was_credited_as_a_test_run(tmp_path, command):
    assert _rc(tmp_path, command) == 2


@pytest.mark.parametrize("command", A_RUN)
def test_runner_command_word_is_a_test_receipt(tmp_path, command):
    assert _rc(tmp_path, command) == 0


def test_composite_failed_run_is_still_a_failed_test_receipt(tmp_path):
    lines = [edit(), bash("pytest && ruff check .", "b1"), result("b1", "Exit code 1")]
    path = write_transcript(tmp_path, lines)
    assert run_hook({"transcript_path": path}, profile="standard")[0] == 2


EXTENDED_RUN = ["make test", "make check", "bundle exec rspec", "rspec spec/", "phpunit",
                "dotnet test", "deno test", "ctest", "npm t", "pnpm run t"]


@pytest.mark.parametrize("command", EXTENDED_RUN)
def test_extended_runner_is_a_test_receipt(tmp_path, command):
    assert _rc(tmp_path, command) == 0


@pytest.mark.parametrize("command", ["make build", "npm tick", "echo make test"])
def test_extended_runner_lookalikes_are_not_receipts(tmp_path, command):
    assert _rc(tmp_path, command) == 2


def test_test_run_pattern_and_classify_match_delegation_report():
    report = load_hook(HOOKS / "delegation-report.py")
    assert load_hook().TEST_RUN.pattern == report.TEST_RUN.pattern
    assert report.classify("Bash", {"command": "make test"}) == "test"
