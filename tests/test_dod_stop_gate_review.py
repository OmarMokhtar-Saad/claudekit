"""Review check of dod-stop-gate.py: a push/PR after the last edit needs a reviewer subagent."""
import sys

import pytest
from _dod_stop_fixtures import (
    HOOKS,
    agent,
    bash,
    edit,
    mutant_hook,
    result,
    run_hook_io,
    stop_payload,
    system_message,
    write_transcript,
)

sys.path.insert(0, str(HOOKS))
import dod_checks  # noqa: E402

BASE = [edit(), bash("pytest -q", "b1"), result("b1")]
PUSH = [bash("git push origin x", "p1"), result("p1")]
BLOCK = {"CK_DOD_REVIEW": "block"}


def _run(tmp_path, lines, extra_env=None, **payload):
    path = write_transcript(tmp_path, lines)
    return run_hook_io(stop_payload(path, **payload), extra_env=extra_env)


def test_push_without_reviewer_warns_on_stdout(tmp_path):
    code, out, err = _run(tmp_path, BASE + PUSH)
    assert code == 0 and err == ""
    assert dod_checks.REVIEW_MSG in system_message(out)


def test_push_without_reviewer_blocks_when_opted_in(tmp_path):
    code, out, err = _run(tmp_path, BASE + PUSH, BLOCK)
    assert code == 2 and dod_checks.REVIEW_MSG in err and "blocks once" in err


@pytest.mark.parametrize("command", ["git -C /x push", "cd x && git push", "gh pr create"])
def test_push_spellings_count(tmp_path, command):
    lines = BASE + [bash(command, "p1"), result("p1")]
    assert _run(tmp_path, lines, BLOCK)[0] == 2


@pytest.mark.parametrize("name", ["Agent", "Task"])
@pytest.mark.parametrize("kind", ["code-reviewer", "reviewer"])
def test_reviewer_after_push_clears(tmp_path, name, kind):
    lines = BASE + PUSH + [agent("a1", kind, name), result("a1")]
    assert _run(tmp_path, lines, BLOCK)[:2] == (0, "")


def test_reviewer_before_last_edit_is_still_owed(tmp_path):
    lines = [edit(), agent("a1"), result("a1"), edit("b.py", "e2"),
             bash("pytest -q", "b1"), result("b1")] + PUSH
    assert _run(tmp_path, lines, BLOCK)[0] == 2


def test_verifier_is_not_a_review(tmp_path):
    lines = BASE + PUSH + [agent("a1", "verifier"), result("a1")]
    assert _run(tmp_path, lines, BLOCK)[0] == 2


@pytest.mark.parametrize("lines", [
    BASE,
    BASE + [bash('echo "git push"', "p1"), result("p1")],
    BASE + [bash("cat <<'EOF'\ngit push\nEOF", "p1"), result("p1")],
    BASE + [bash("git push", "p1"), result("p1", "Exit code 1", is_error=True)],
])
def test_no_real_push_is_silent(tmp_path, lines):
    assert _run(tmp_path, lines, BLOCK)[:2] == (0, "")


def test_typo_mode_never_blocks(tmp_path):
    code, out, err = _run(tmp_path, BASE + PUSH, {"CK_DOD_REVIEW": "blokc"})
    assert code == 0 and dod_checks.REVIEW_MSG in system_message(out)


def test_off_stop_active_and_minimal_are_silent(tmp_path):
    lines = BASE + PUSH
    assert _run(tmp_path, lines, {"CK_DOD_REVIEW": "off"})[:2] == (0, "")
    assert _run(tmp_path, lines, BLOCK, stop_hook_active=True)[:2] == (0, "")
    path = write_transcript(tmp_path, lines)
    code, out, _ = run_hook_io(stop_payload(path), profile="minimal", extra_env=BLOCK)
    assert (code, out) == (0, "")


def _checks_mutant(tmp_path, old, new):
    hook = mutant_hook(tmp_path / "m", "if context_hot(path):", "if context_hot(path):")
    target = hook.parent / "dod_checks.py"
    src = (HOOKS / "dod_checks.py").read_text(encoding="utf-8")
    assert src.count(old) == 1, old
    target.write_text(src.replace(old, new), encoding="utf-8")
    return hook


def test_mutant_failed_filter_dropped(tmp_path):
    hook = _checks_mutant(tmp_path, "events = [e for e in events if e[2] is None or e[2] not "
                          "in failed]", "events = list(events)")
    lines = BASE + [bash("git push", "p1"), result("p1", "x", is_error=True)]
    path = write_transcript(tmp_path, lines)
    assert run_hook_io(stop_payload(path), hook_path=hook, extra_env=BLOCK)[0] == 2


def test_mutant_push_pattern_dead(tmp_path):
    hook = _checks_mutant(tmp_path, 'PUSHING = re.compile(r"^(?:" + _GIT + r"push\\b|gh\\s+pr'
                          '\\s+create\\b)")', 'PUSHING = re.compile(r"(?!)")')
    path = write_transcript(tmp_path, BASE + PUSH)
    assert run_hook_io(stop_payload(path), hook_path=hook, extra_env=BLOCK)[0] == 0


def test_mutant_any_review_counts(tmp_path):
    hook = _checks_mutant(tmp_path, 'k == "review" and s > last_edit', 'k == "review"')
    lines = [edit(), agent("a1"), result("a1"), edit("b.py", "e2"),
             bash("pytest -q", "b1"), result("b1")] + PUSH
    path = write_transcript(tmp_path, lines)
    assert run_hook_io(stop_payload(path), hook_path=hook, extra_env=BLOCK)[0] == 0
