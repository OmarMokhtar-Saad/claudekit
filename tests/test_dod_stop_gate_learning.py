"""Learning check of dod-stop-gate.py: edits need a routed reflection-receipt (opt-in)."""
import hashlib
import json
import os
import sys
from types import SimpleNamespace

import pytest
from _dod_stop_fixtures import (
    HOOKS,
    bash,
    edit,
    result,
    run_hook_io,
    stop_payload,
    system_message,
    write_transcript,
)

sys.path.insert(0, str(HOOKS))
import dod_checks  # noqa: E402

GREEN = [edit(), bash("pytest -q", "b1"), result("b1")]


def _ledger(tmp_path, rows=None):
    """Env pointing at a ledger dir; `rows` seeds session s1's ledger (None: no file)."""
    led = tmp_path / "led"
    if rows is not None:
        led.mkdir(mode=0o700)
        (led / (hashlib.sha256(b"s1").hexdigest()[:32] + ".jsonl")).write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return {"CLAUDEKIT_REFLECTION_DIR": str(led)}


def _run(tmp_path, env, mode=None, session="s1"):
    if mode:
        env = dict(env, CK_DOD_LEARNING=mode)
    path = write_transcript(tmp_path, GREEN)
    payload = stop_payload(path, **({"session_id": session} if session else {}))
    return run_hook_io(payload, extra_env=env)


def test_default_is_off_and_never_loads_reflection():
    def boom():
        raise AssertionError("loader called")
    assert dod_checks.evaluate([(1, "a.py", None)], [], set(), {}, "s1", boom) == ([], [])


def test_warn_without_ledger_file(tmp_path):
    code, out, err = _run(tmp_path, _ledger(tmp_path), "warn")
    assert code == 0 and err == "" and dod_checks.LEARNING_MSG in system_message(out)


def test_block_without_ledger_file(tmp_path):
    code, _, err = _run(tmp_path, _ledger(tmp_path), "block")
    assert code == 2 and dod_checks.LEARNING_MSG in err


def test_routed_receipt_clears(tmp_path):
    env = _ledger(tmp_path, [{"kind": "reflection-receipt",
                              "durableDisposition": "nothing-durable"}])
    assert _run(tmp_path, env, "block")[:2] == (0, "")


def test_bad_disposition_is_still_owed(tmp_path):
    env = _ledger(tmp_path, [{"kind": "reflection-receipt", "durableDisposition": "bogus"}])
    assert _run(tmp_path, env, "block")[0] == 2


def test_no_session_id_is_silent(tmp_path):
    assert _run(tmp_path, _ledger(tmp_path), "block", session=None)[:2] == (0, "")


def _ref(path, **attrs):
    base = dict(ledger_dir_trusted=lambda: True, ledger_path=lambda s: path,
                DISPOSITIONS=("nothing-durable",), entries=lambda s: [])
    return SimpleNamespace(**dict(base, **attrs))


def test_symlinked_ledger_is_unknown(tmp_path):
    target = tmp_path / "real.jsonl"
    target.write_text("")
    link = tmp_path / "link.jsonl"
    link.symlink_to(target)
    assert dod_checks.learning_routed("s1", lambda: _ref(link)) is None


def test_foreign_owned_ledger_is_unknown(tmp_path):
    ledger = tmp_path / "s1.jsonl"
    ledger.write_text("")
    assert dod_checks.learning_routed("s1", lambda: _ref(ledger),
                                      getuid=lambda: os.getuid() + 1) is None


def test_loader_failures_are_unknown(tmp_path):
    def raising():
        raise RuntimeError("x")
    ledger = tmp_path / "s1.jsonl"
    ledger.write_text("")

    def bad_entries(session):
        raise OSError("x")
    assert dod_checks.learning_routed("s1", raising) is None
    assert dod_checks.learning_routed("s1", lambda: None) is None
    assert dod_checks.learning_routed("s1", lambda: _ref(ledger, entries=bad_entries)) is None


@pytest.mark.parametrize("session", [None, "", "  ", 5])
def test_invalid_session_is_unknown(session):
    assert dod_checks.learning_routed(session, lambda: _ref(None)) is None
