"""CI gate: the dispatcher's noop path stays under one pinned latency ceiling."""

from __future__ import annotations

import json
import os
import shutil

import pytest
from hook_latency_load import current_ceiling
from hook_latency_probe import (
    CEILING_ENV,
    REPO_ROOT,
    _ceiling_from_baseline,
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


@pytest.mark.parametrize("tool", ["Bash", "Edit"])
def test_bash_and_edit_probe_exit_zero(tool):
    assert time_dispatch_once(tool=tool) > 0


@pytest.mark.serial
def test_per_tool_slow_handler_is_measured(tmp_path):
    hooks = _copied_hooks(tmp_path)
    (hooks / "slow-probe.sh").write_text("#!/usr/bin/env bash\nsleep 0.3\nexit 0\n")
    registry = hooks / "dispatch-registry.json"
    data = json.loads(registry.read_text())
    data["events"]["PreToolUse"].append(
        {
            "id": "slow-probe",
            "file": "slow-probe.sh",
            "runner": "bash",
            "tier": "advisory",
            "matcher": "Bash",
        }
    )
    registry.write_text(json.dumps(data))
    bash_ms = median_dispatch_ms(runs=3, warmups=1, hooks_dir=hooks, tool="Bash")
    noop_ms = median_dispatch_ms(runs=3, warmups=1, hooks_dir=hooks, tool="NoSuchTool")
    assert bash_ms - noop_ms >= 200.0


@pytest.mark.serial
@pytest.mark.parametrize("tool", ["Bash", "Edit"])
def test_tool_dispatch_median_is_under_the_ceiling(tool):
    load_before = os.getloadavg()[0]
    median = median_dispatch_ms(tool=tool)
    load = max(load_before, os.getloadavg()[0])
    ceiling, note = current_ceiling(ceiling_ms(tool=tool), load)
    message = verdict(median, ceiling)
    assert message is None, f"{tool}: {message} {note}".strip()


def test_ceiling_rounds_three_times_up_to_50ms():
    assert _ceiling_from_baseline(300) == 900
    assert _ceiling_from_baseline(301) == 950
    assert _ceiling_from_baseline(0.4) == 50
