"""Behaviour of dod-stop-gate.py: red transcripts block, verified ones do not."""
import pytest
from _dod_stop_fixtures import (
    HOOKS,
    bash,
    edit,
    load_hook,
    red,
    result,
    run_hook,
    run_hook_io,
    system_message,
    usage_record,
    use,
    write_transcript,
)


def _verdict(tmp_path, lines, profile="standard", **extra):
    path = write_transcript(tmp_path, lines)
    return run_hook(dict(transcript_path=path, **extra), profile=profile)


def test_c1_edit_without_verification_blocks(tmp_path):
    code, err = _verdict(tmp_path, [edit()])
    assert code == 2 and "dod-stop-gate" in err and "a.py" in err


def test_c2_is_error_without_exit_prefix_blocks(tmp_path):
    code, err = _verdict(tmp_path, [edit(), bash("pytest"), result("b1", "boom", True)])
    assert code == 2 and "failed" in err


def test_c2b_exit_code_prefix_without_is_error_blocks(tmp_path):
    code, _ = _verdict(tmp_path, [edit(), bash("pytest"), result("b1", "Exit code 1\nFAILED")])
    assert code == 2


def test_c3_passing_verifications_allow(tmp_path):
    passing = [
        [edit(), bash("python3 -m pytest"), result("b1")],
        [edit(), bash("ruff check ."), result("b1")],
        [edit(), use("a1", "Agent", subagent_type="verifier"), result("a1")],
    ]
    assert [_verdict(tmp_path, lines)[0] for lines in passing] == [0, 0, 0]


def test_c17_failed_test_not_cleared_by_later_lint(tmp_path):
    lines = [edit(), bash("pytest", "b1"), result("b1", "boom", True),
             bash("ruff check .", "b2"), result("b2")]
    code, err = _verdict(tmp_path, lines)
    assert code == 2 and "latest test run failed" in err


def test_c18_failed_test_not_cleared_by_later_reviewer(tmp_path):
    lines = [edit(), bash("pytest", "b1"), result("b1", "boom", True),
             use("a1", "Agent", subagent_type="reviewer"), result("a1")]
    assert _verdict(tmp_path, lines)[0] == 2


def test_c19_later_passing_test_clears_failed_test(tmp_path):
    lines = [edit(), bash("pytest", "b1"), result("b1", "boom", True),
             bash("pytest", "b2"), result("b2")]
    assert _verdict(tmp_path, lines)[0] == 0


def test_c20_failing_lint_after_passing_test_blocks(tmp_path):
    lines = [edit(), bash("pytest", "b1"), result("b1"),
             bash("ruff check .", "b2"), result("b2", "boom", True)]
    assert _verdict(tmp_path, lines)[0] == 2


def test_c21_failed_test_before_last_edit_is_stale(tmp_path):
    # Lint-only fallback is pinned by C3 (rule 4); not duplicated here.
    lines = [bash("pytest", "b1"), result("b1", "boom", True), edit(),
             bash("ruff check .", "b2"), result("b2")]
    assert _verdict(tmp_path, lines)[0] == 0


def test_c22_pending_test_fails_open(tmp_path):
    lines = [edit(), bash("pytest", "b1"), bash("ruff check .", "b2"), result("b2")]
    assert _verdict(tmp_path, lines)[0] == 0


def test_c23_composite_command_is_classified_as_test(tmp_path):
    lines = [edit(), bash("pytest && ruff check .", "b1"), result("b1", "Exit code 1\nFAILED"),
             bash("ruff check .", "b2"), result("b2")]
    assert _verdict(tmp_path, lines)[0] == 2


def test_c4_receipt_before_last_edit_blocks(tmp_path):
    code, _ = _verdict(tmp_path, [bash("pytest"), result("b1"), edit()])
    assert code == 2


def test_c5_non_code_edits_allow_and_notebook_path_is_read(tmp_path):
    for lines in ([edit("notes.md")], [edit("/r/.claude/plans/x.py")], []):
        assert _verdict(tmp_path, lines)[0] == 0
    code, _ = _verdict(tmp_path, [edit("x.ipynb", name="NotebookEdit")])
    assert code == 2


def test_c6_stop_hook_active_allows_once(tmp_path):
    for key in ("stop_hook_active", "stopHookActive"):
        assert _verdict(tmp_path, [edit()], **{key: True})[0] == 0


def test_c7_profile_gates_the_block(tmp_path):
    assert _verdict(tmp_path, [edit()], profile="minimal")[0] == 0
    assert _verdict(tmp_path, [edit()], profile="standard")[0] == 2
    assert _verdict(tmp_path, [edit()], profile="strict")[0] == 2


@pytest.mark.parametrize("profile", ["Minimal", " MINIMAL "])
def test_c7b_non_canonical_minimal_spelling_does_not_turn_the_gate_off(tmp_path, profile):
    assert _verdict(tmp_path, [edit()], profile=profile)[0] == 2


def test_c8_fail_open_on_bad_input(tmp_path):
    garbage = tmp_path / "bin.jsonl"
    garbage.write_bytes(bytes(range(256)) * 50)
    cases = [dict(raw="{not json"), dict(raw="[1, 2]"), dict(payload={}),
             dict(payload={"transcript_path": str(tmp_path / "nope.jsonl")}),
             dict(payload={"transcript_path": str(garbage)})]
    assert [run_hook(**case)[0] for case in cases] == [0] * len(cases)


def test_c9_test_run_pattern_matches_delegation_report():
    ours = load_hook().TEST_RUN.pattern
    assert ours == load_hook(HOOKS / "delegation-report.py").TEST_RUN.pattern


def test_c12_high_context_downgrades_to_advisory(tmp_path):
    hot = red(tmp_path, [usage_record(130000)])
    code, out, err = run_hook_io({"transcript_path": hot}, warn=120000)
    assert code == 0 and err == ""
    assert "downgraded to advisory" in system_message(out)
    cool = red(tmp_path, [usage_record(1000)])
    assert run_hook({"transcript_path": cool}, warn=120000)[0] == 2
