"""Each ported CI guard must flag a bad tree and stay silent on a good one."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest

from ci_checks.helpers.loader import load_script, make_root

SHA = "a" * 40
BYPASS = "run: claude -p --dangerously-skip-permissions\n"
SETTINGS = '{"hooks": [{"command": "bash .claude/hooks/gate.sh"}]}'


@pytest.fixture
def guards(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    return load_script(monkeypatch, "ci_checks_guards")


def _workflow(tmp_path: Path, uses: str) -> Path:
    text = f"jobs:\n  j:\n    steps:\n      - uses: {uses}\n"
    return make_root(tmp_path, {".github/workflows/w.yml": text})


def test_dangling_hook_reference_is_reported(guards, tmp_path):
    root = make_root(tmp_path, {".claude/settings.json": SETTINGS})
    assert "gate.sh" in guards.guard_settings_hooks(root)


def test_invalid_settings_json_is_reported(guards, tmp_path):
    root = make_root(tmp_path, {".claude/settings.json": "{not json"})
    assert guards.guard_settings_hooks(root)


def test_settings_with_existing_hooks_is_clean(guards, tmp_path):
    files = {".claude/settings.json": SETTINGS, ".claude/hooks/gate.sh": "exit 0\n"}
    assert guards.guard_settings_hooks(make_root(tmp_path, files)) == []


def test_bypass_is_flagged(guards, tmp_path):
    root = make_root(tmp_path, {".claude/agents/x.md": BYPASS})
    problems = guards.guard_no_skip_permissions(root)
    assert problems[0] == "Forbidden --dangerously-skip-permissions invocation found:"
    assert problems[1].startswith(".claude/agents/x.md:1:")


def test_clean_tree_passes(guards, tmp_path):
    root = make_root(tmp_path, {".claude/agents/x.md": "nothing here\n"})
    assert guards.guard_no_skip_permissions(root) == []


def test_loop_start_is_exempt(guards, tmp_path):
    root = make_root(tmp_path, {".claude/commands/loop-start.md": BYPASS})
    assert guards.guard_no_skip_permissions(root) == []


def test_missing_ops_script_is_reported(guards, tmp_path):
    root = make_root(tmp_path, {".claude/operations/scripts/shared.py": ""})
    problems = guards.guard_ops_scripts(root)
    assert len(problems) == 1
    assert "review-record.py" in problems[0]


def test_present_ops_scripts_are_clean(guards, tmp_path):
    files = {
        ".claude/operations/scripts/review-record.py": "",
        ".claude/operations/scripts/shared.py": "",
    }
    assert guards.guard_ops_scripts(make_root(tmp_path, files)) == []


def test_tag_ref_is_flagged(guards, tmp_path):
    assert guards.guard_action_pins(_workflow(tmp_path, "actions/checkout@v4"))


def test_full_sha_with_comment_passes(guards, tmp_path):
    assert guards.guard_action_pins(_workflow(tmp_path, f"actions/checkout@{SHA} # v1")) == []


def test_short_sha_is_flagged(guards, tmp_path):
    assert guards.guard_action_pins(_workflow(tmp_path, "actions/checkout@abcd"))


def test_local_action_passes(guards, tmp_path):
    assert guards.guard_action_pins(_workflow(tmp_path, "./local")) == []


def test_yaml_extension_workflow_is_scanned(guards, tmp_path):
    text = "jobs:\n  j:\n    steps:\n      - uses: actions/checkout@v4\n"
    root = make_root(tmp_path, {".github/workflows/w.yaml": text})
    assert guards.guard_action_pins(root)


def test_latest_is_flagged(guards, tmp_path):
    root = make_root(tmp_path, {"templates/mcp/a.json": '"@scope/pkg@latest"\n'})
    assert guards.guard_mcp_floating(root)


def test_pinned_version_passes(guards, tmp_path):
    root = make_root(tmp_path, {"templates/mcp/a.json": '"@scope/pkg@1.2.3"\n'})
    assert guards.guard_mcp_floating(root) == []
