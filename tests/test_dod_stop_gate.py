"""Behaviour of dod-stop-gate.py: red transcripts block, verified ones do not."""
from _dod_stop_fixtures import (
    HOOKS,
    bash,
    edit,
    load_hook,
    red,
    result,
    run_hook,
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
    code, err = run_hook({"transcript_path": hot}, warn=120000)
    assert code == 0 and "downgraded to advisory" in err
    cool = red(tmp_path, [usage_record(1000)])
    assert run_hook({"transcript_path": cool}, warn=120000)[0] == 2
