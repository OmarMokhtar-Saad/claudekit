"""``checks:<id>`` in the runner's id grammar."""
from __future__ import annotations

import pytest

from claudekit.queue import runner_args
from queue_flow.helpers.runner_fakes import BATCH, NONCE, SHA


def test_check_id_is_a_test_id():
    for good in ("checks:ruff", "checks:gen-docs", "checks:a", "checks:" + "a" * 40):
        assert runner_args.is_check_id(good)
        assert runner_args.is_test_id(good)


@pytest.mark.parametrize("bad", [
    "checks:", "checks:Ruff", "checks:1ruff", "checks:-ruff", "checks:ru_ff", "checks:ru ff",
    "checks:ruff\n", "checks:a/b", "checks:..", "CHECKS:ruff", "checks:" + "a" * 41, None, 3,
])
def test_check_id_rejects_uppercase_slash_dotdot_and_space(bad):
    assert not runner_args.is_check_id(bad)
    assert not runner_args.is_test_id(bad)


def test_failing_command_accepts_a_mixed_list():
    cmd = runner_args.parse(f"failing {BATCH} {SHA} {NONCE} checks:ruff tests/a.py::t checks:mypy")
    assert cmd.tests == ("checks:ruff", "tests/a.py::t", "checks:mypy")


@pytest.mark.parametrize("bad", ["checks:../x", "checks:a/b"])
def test_failing_command_rejects_checks_with_a_path_part(bad):
    with pytest.raises(runner_args.ArgError) as err:
        runner_args.parse(f"failing {BATCH} {SHA} {NONCE} {bad}")
    assert err.value.reason == "bad_test_id"


def test_start_still_takes_no_ids():
    with pytest.raises(runner_args.ArgError) as err:
        runner_args.parse(f"start {BATCH} {SHA} {NONCE} checks:ruff")
    assert err.value.reason == "bad_arity"
