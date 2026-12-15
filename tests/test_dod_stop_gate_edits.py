"""dod-stop-gate edit detection: failed edits, suffix matching, hostile JSON lines."""
import pytest
from _dod_stop_fixtures import edit, mutant_hook, result, run_hook, write_transcript


def _rc(tmp_path, lines, hook_path=None):
    path = write_transcript(tmp_path, lines)
    kwargs = {"hook_path": hook_path} if hook_path else {}
    return run_hook({"transcript_path": path}, profile="standard", **kwargs)


def test_failed_edit_is_not_an_edit(tmp_path):
    lines = [edit(tool_id="e1"), result("e1", "denied", is_error=True)]
    assert _rc(tmp_path, lines)[0] == 0


def test_earlier_good_edit_still_counts_after_a_failed_one(tmp_path):
    lines = [edit("a.py", "e0"), edit("b.py", "e1"), result("e1", "denied", True)]
    code, message = _rc(tmp_path, lines)
    assert code == 2 and "a.py" in message


def test_successful_edit_result_still_blocks(tmp_path):
    assert _rc(tmp_path, [edit(tool_id="e1"), result("e1", "ok")])[0] == 2


@pytest.mark.parametrize("path", ["src/A.PY", "app.vue", "x.php", "lib/a.ex", "Main.KTS",
                                  "w.svelte", "m.dart", "a.lua", "S.scala"])
def test_suffix_is_case_insensitive_and_wide(tmp_path, path):
    assert _rc(tmp_path, [edit(path)])[0] == 2


@pytest.mark.parametrize("path", ["notes.md", "/r/.claude/plans/x.py"])
def test_non_code_paths_stay_ungated(tmp_path, path):
    assert _rc(tmp_path, [edit(path)])[0] == 0


HOSTILE = "[" * 100000 + "]" * 100000


def test_recursion_error_line_does_not_disable_the_gate(tmp_path):
    assert _rc(tmp_path, [edit(), HOSTILE])[0] == 2


def test_recursion_mutant_fails_open(tmp_path):
    mutant = mutant_hook(tmp_path / "m", "except (ValueError, RecursionError):",
                         "except ValueError:")
    assert _rc(tmp_path, [edit(), HOSTILE], hook_path=mutant)[0] == 0
