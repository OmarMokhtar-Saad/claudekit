"""Behavioral tests for .claude/hooks/read-dedupe.py (real subprocess, real state files)."""

import json
import os
import stat

import pytest
from read_dedupe_helpers import edit, hint_of, hints, read, run_hook, state_rows

F = "/proj/a.py"


def fired(result_list):
    return [i + 1 for i, h in enumerate(result_list) if h]


def test_silent_on_first_and_second_read(tmp_path):
    assert hints(tmp_path, [read(F)] * 2) == ["", ""]


def test_hints_on_the_third_overlapping_read(tmp_path):
    out = hints(tmp_path, [read(F)] * 2)
    assert out == ["", ""]
    result = run_hook(tmp_path, *read(F))
    assert result.returncode == 0 and result.stderr == ""
    assert json.loads(result.stdout)["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert F in hint_of(result)


def test_overlapping_but_not_identical_ranges_count(tmp_path):
    out = hints(tmp_path, [read(F, 1, 100), read(F, 50, 100), read(F, 90, 30)])
    assert fired(out) == [3]


def test_disjoint_ranges_do_not_count(tmp_path):
    out = hints(tmp_path, [read(F, 1, 10), read(F, 20, 10), read(F, 40, 10)])
    assert out == ["", "", ""]


def test_bare_read_is_the_default_page(tmp_path):
    assert fired(hints(tmp_path, [read(F), read(F, 50, 10), read(F, 55, 10)])) == [3]
    other = "/proj/b.py"
    assert hints(tmp_path, [read(other), read(other, 3000, 10), read(other, 3000, 10)]) == [
        "", "", ""]


def test_a_write_clears_the_path(tmp_path):
    seq = [read(F), read(F), edit(F, "Write"), read(F), read(F), read(F)]
    assert fired(hints(tmp_path, seq, session="w1")) == [6]
    assert hints(tmp_path, [read(F), read(F), edit(F), read(F)], session="w2") == [""] * 4


def test_a_write_to_another_file_does_not_clear(tmp_path):
    seq = [read(F), read(F), edit("/proj/b.py", "Write"), read(F)]
    assert fired(hints(tmp_path, seq)) == [4]


def test_sessions_and_paths_are_independent(tmp_path):
    hints(tmp_path, [read(F)] * 2, session="s1")
    assert hints(tmp_path, [read(F)], session="s2") == [""]
    assert hints(tmp_path, [read("/proj/other.py")], session="s1") == [""]


def test_cadence_is_every_third(tmp_path):
    out = hints(tmp_path, [read(F)] * 30)
    assert fired(out) == list(range(3, 31, 3))


def test_state_is_bounded_and_cadence_survives_the_cap(tmp_path):
    out = hints(tmp_path, [read(F)] * 30)
    assert len(state_rows(tmp_path, F)) <= 20
    assert fired(out)[-4:] == [21, 24, 27, 30]
    state_file = tmp_path / ".claude" / "hooks" / ".state" / "read-dedupe-s1.json"
    assert state_file.stat().st_size < 4096


def test_env_opt_out_silences(tmp_path):
    hints(tmp_path, [read(F)] * 2)
    result = run_hook(tmp_path, *read(F), env={"CK_NO_READ_DEDUPE": "1"})
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.parametrize("tool", ["Bash", "Grep", "Glob"])
def test_non_read_tools_are_ignored(tmp_path, tool):
    out = hints(tmp_path, [(tool, {"file_path": F})] * 4)
    assert out == [""] * 4


@pytest.mark.parametrize("raw", [
    "not json", "[]", json.dumps({"tool_name": "Read"}),
    json.dumps({"tool_name": "Read", "tool_input": {"file_path": F, "offset": True,
                                                    "limit": "9"}}),
])
def test_fails_open_on_bad_input(tmp_path, raw):
    result = run_hook(tmp_path, "Read", {}, raw=raw)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_fails_open_on_corrupt_state(tmp_path):
    state_dir = tmp_path / ".claude" / "hooks" / ".state"
    state_dir.mkdir(parents=True)
    (state_dir / "read-dedupe-s1.json").write_text("{broken", encoding="utf-8")
    result = run_hook(tmp_path, *read(F))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_fails_open_when_state_dir_is_a_file(tmp_path):
    (tmp_path / ".claude" / "hooks").mkdir(parents=True)
    (tmp_path / ".claude" / "hooks" / ".state").write_text("x", encoding="utf-8")
    result = run_hook(tmp_path, *read(F))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory modes")
def test_hint_still_emitted_when_the_save_fails(tmp_path):
    hints(tmp_path, [read(F)] * 2)
    state_dir = tmp_path / ".claude" / "hooks" / ".state"
    state_dir.chmod(0o500)
    try:
        result = run_hook(tmp_path, *read(F))
    finally:
        state_dir.chmod(stat.S_IRWXU)
    assert result.returncode == 0 and result.stderr == ""
    assert F in hint_of(result)
