"""``ck queue quarantine`` through the real parser, and the waiver note on ``queue show``."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from queue_flow.helpers.board_fixture import run_ck
from tests.queue_flow.helpers.dispatch_fakes import Rig
from tests.queue_flow.helpers.lease_rig import ready, reply

GOOD = "tests/test_a.py::test_slow"
OLD = "tests/test_a.py::test_old"


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _entry(test: str, added: int, expires: int) -> dict:
    return {"test": test, "reason": "times out under load",
            "added": (_today() + timedelta(added)).isoformat(),
            "expires": (_today() + timedelta(expires)).isoformat()}


def _write_list(tmp_path: Path, text: str) -> None:
    target = tmp_path / "home" / ".claude" / "queue" / "quarantine.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    target.chmod(0o600)


def _run(tmp_path: Path, *argv: str) -> str:
    out = run_ck(tmp_path, "quarantine", *argv)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _root(tmp_path: Path) -> Path:
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    return state


def test_active_and_expired_entries(tmp_path):
    entries = [_entry(GOOD, -1, 5), _entry(OLD, -9, -2)]
    _write_list(tmp_path, json.dumps({"version": 1, "repos": {"demo": entries}}))
    out = _run(tmp_path, "--root", str(_root(tmp_path)), "--repo", "demo").splitlines()
    assert f"demo: {GOOD}  active  " in out[0] and "times out under load" in out[0]
    assert f"demo: {OLD}  expired  " in out[1]


def test_load_error_is_shown_and_exits_zero(tmp_path):
    _write_list(tmp_path, "{not json")
    out = _run(tmp_path, "--root", str(_root(tmp_path)), "--repo", "demo")
    assert "demo: list error: bad_json" in out
    assert "list error: bad_json" in _run(tmp_path, "--root", str(_root(tmp_path)))


def test_only_the_last_ten_hits_are_shown(tmp_path):
    state = _root(tmp_path)
    from claudekit.queue.quarantine_journal import QuarantineJournal

    journal = QuarantineJournal(state / "quarantine.log", lambda: datetime.now(timezone.utc))
    for n in range(12):
        assert journal.record_hit("demo", f"batch-{n:02d}", "a" * 40, "suite", [GOOD])
    out = _run(tmp_path, "--root", str(state), "--repo", "demo")
    assert "no quarantine list" in out
    assert out.count("demo: hit ") == 10
    assert "batch-11" in out and "batch-01" not in out


def test_role_pro_points_at_the_dispatcher(tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"role": "pro", "mirror_dir": str(tmp_path / "mirror")}))
    out = _run(tmp_path, "--config", str(cfg))
    assert "quarantine list lives on the dispatcher machine (Air)" in out
    assert "no quarantine list" not in out


def test_queue_show_carries_the_waiver_note(tmp_path):
    rig = Rig(tmp_path, [ready()])
    rig.tick()
    reply(rig, "done", exit=0, duration_s=120, failed_tests=[],
          quarantined_failed=[GOOD, "evil; rm -rf /"])
    rig.tick(10)
    pr = rig.queue().entries[0].pr
    out = run_ck(tmp_path, "show", str(pr), "--root", str(rig.cfg.state_dir), "--repo", "demo")
    assert out.returncode == 0, out.stderr
    assert f"would land (dry); waived (quarantine list): {GOOD}" in out.stdout
    assert "evil" not in out.stdout
