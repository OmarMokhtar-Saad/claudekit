"""CI gate: the dispatcher's noop path stays under one pinned latency ceiling."""

from __future__ import annotations

import shutil

import pytest
from hook_latency_probe import (
    CEILING_ENV,
    REPO_ROOT,
    ceiling_ms,
    median_dispatch_ms,
    time_dispatch_once,
    verdict,
)


def _copied_hooks(tmp_path, body=None, prefix=None):
    hooks = tmp_path / "hooks"
    shutil.copytree(REPO_ROOT / ".claude" / "hooks", hooks)
    path = hooks / "dispatch.sh"
    if body is not None:
        path.write_text(body)
    if prefix is not None:
        first, rest = path.read_text().split("\n", 1)
        path.write_text(first + "\n" + prefix + "\n" + rest)
        assert prefix in path.read_text()
    return hooks


@pytest.mark.serial
def test_dispatch_median_is_under_the_ceiling():
    median = median_dispatch_ms()
    assert verdict(median, ceiling_ms()) is None, verdict(median, ceiling_ms())


def test_verdict_flags_only_values_over_the_ceiling():
    assert "exceeds ceiling" in (verdict(50.0, 10.0) or "")
    assert verdict(5.0, 10.0) is None
    assert verdict(10.0, 10.0) is None


@pytest.mark.serial
def test_env_override_reaches_the_gate_comparison(monkeypatch):
    monkeypatch.setenv(CEILING_ENV, "0.001")
    assert ceiling_ms() == 0.001
    message = verdict(time_dispatch_once(), ceiling_ms())
    assert message is not None and "exceeds ceiling" in message


@pytest.mark.serial
def test_a_slowed_dispatcher_is_measured(tmp_path):
    hooks = _copied_hooks(tmp_path, prefix="sleep 0.3")
    assert median_dispatch_ms(runs=3, warmups=1, hooks_dir=hooks) >= 250.0


@pytest.mark.parametrize("bad", ["abc", "0", "-5"])
def test_bad_ceiling_values_are_rejected(bad):
    with pytest.raises(ValueError):
        ceiling_ms({CEILING_ENV: bad})


@pytest.mark.serial
def test_a_broken_dispatcher_does_not_pass_as_fast(tmp_path):
    hooks = _copied_hooks(tmp_path, body="#!/usr/bin/env bash\nexit 7\n")
    with pytest.raises(RuntimeError):
        time_dispatch_once(hooks_dir=hooks)
