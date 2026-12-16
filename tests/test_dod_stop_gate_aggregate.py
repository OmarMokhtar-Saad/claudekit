"""One message, one interruption: dod-stop-gate.py reports every failing check together.

Review owed needs a push AFTER the last edit and delivery-stale needs NO delivery after it,
so those two never fire together; ordering and the warning tail use review + learning.
"""
import sys

from _dod_stop_fixtures import (
    HOOKS,
    bash,
    edit,
    mutant_hook,
    result,
    run_hook_io,
    stop_payload,
    system_message,
    usage_record,
    write_transcript,
)

sys.path.insert(0, str(HOOKS))
import dod_checks  # noqa: E402

TESTED = [bash("pytest -q", "b1"), result("b1")]
PUSH = [bash("git push", "p1"), result("p1")]
REVIEW_BLOCK = {"CK_DOD_REVIEW": "block"}


def _env(tmp_path, **modes):
    return dict(modes, CLAUDEKIT_REFLECTION_DIR=str(tmp_path / "led"))


def _run(tmp_path, lines, extra_env=None, **kw):
    path = write_transcript(tmp_path, lines)
    return run_hook_io(stop_payload(path, session_id="s1"), extra_env=extra_env, **kw)


def test_verification_and_new_block_share_one_message(tmp_path):
    env = _env(tmp_path, CK_DOD_REVIEW="block", CK_DOD_LEARNING="block")
    code, _, err = _run(tmp_path, [edit()] + PUSH, env)
    assert code == 2
    assert err.startswith("dod-stop-gate: code files were edited")
    assert "\n- " + dod_checks.REVIEW_MSG in err
    assert err.index(dod_checks.REVIEW_MSG) < err.index(dod_checks.LEARNING_MSG)


def test_only_new_check_blocks_with_green_tests(tmp_path):
    code, _, err = _run(tmp_path, [edit()] + TESTED + PUSH, REVIEW_BLOCK)
    assert code == 2 and err.startswith("dod-stop-gate: " + dod_checks.REVIEW_MSG)


def test_block_and_warn_mix(tmp_path):
    env = _env(tmp_path, CK_DOD_REVIEW="block", CK_DOD_LEARNING="warn")
    code, _, err = _run(tmp_path, [edit()] + TESTED + PUSH, env)
    assert code == 2 and "\nAlso (warning): " + dod_checks.LEARNING_MSG in err


def test_warn_only_is_advisory_on_stdout(tmp_path):
    code, out, err = _run(tmp_path, [edit()] + TESTED + PUSH)
    assert code == 0 and err == ""
    assert system_message(out).startswith("dod-stop-gate (advisory): ")


def test_hot_context_downgrades_new_blocks(tmp_path):
    lines = [edit()] + TESTED + PUSH + [usage_record(130000)]
    code, out, err = _run(tmp_path, lines, REVIEW_BLOCK, warn=120000)
    assert code == 0 and err == ""
    message = system_message(out)
    assert message.startswith("dod-stop-gate: context at or above")
    assert dod_checks.REVIEW_MSG in message


def test_broken_evaluate_never_changes_the_verdict(tmp_path):
    hook = mutant_hook(tmp_path / "m", "dod_checks.evaluate(", "(lambda *a: 1 / 0)(")
    code, _, err = _run(tmp_path, [edit()], hook_path=hook)
    assert code == 2 and "no verification ran after the last edit" in err
    assert _run(tmp_path, [edit()] + TESTED + PUSH, hook_path=hook)[:2] == (0, "")
