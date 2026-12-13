"""flake_triage CLI `quarantine add/list` with fake runs, fixed date and tmp store."""

import json
from datetime import date

import pytest
from helpers_outcome import FAIL, PASS, FakeRun, load_script

ft = load_script("flake_triage")
D1, D2 = date(2026, 12, 1), date(2026, 12, 4)


def _args(store, **kw):
    a = {"--test": "t::a", "--owner": "alice", "--ticket": "https://t.io/1"}
    a.update({"--" + k: v for k, v in kw.items()})
    argv = ["quarantine", "add", "--cmd", "pytest -q", "--store", str(store)]
    for k, v in a.items():
        if v is not None:
            argv += [k, v]
    return argv


@pytest.mark.parametrize("over", [{"owner": None}, {"ticket": None}, {"ticket": "http://t.io/1"}])
def test_invalid_entry_rejected_before_running(tmp_path, over):
    store, fake = tmp_path / "q.jsonl", FakeRun([PASS])
    assert ft.main(_args(store, **over), run=fake, today=D1) == 2
    assert fake.calls == [] and not store.exists()


def test_flake_is_recorded(tmp_path):
    store, fake = tmp_path / "q.jsonl", FakeRun([FAIL, PASS, PASS])
    assert ft.main(_args(store), run=fake, today=D1) == 0
    rows = [json.loads(x) for x in store.read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0] == {"test": "t::a", "owner": "alice", "ticket": "https://t.io/1",
                       "date": "2026-12-01", "verdict": "flake",
                       "runs": ["fail", "pass", "pass"]}


def test_stable_failure_not_quarantined(tmp_path, capsys):
    store = tmp_path / "q.jsonl"
    assert ft.main(_args(store), run=FakeRun([FAIL]), today=D1) == 2
    assert not store.exists() and "stable-failure" in capsys.readouterr().out


def test_unmeasured_not_quarantined(tmp_path):
    store = tmp_path / "q.jsonl"
    assert ft.main(_args(store), run=FakeRun([PASS, (0, ""), PASS]), today=D1) == 2
    assert not store.exists()


def test_re_add_renews(tmp_path, capsys):
    store = tmp_path / "q.jsonl"
    ft.main(_args(store), run=FakeRun([PASS]), today=D1)
    ft.main(_args(store), run=FakeRun([PASS]), today=D2)
    assert len(store.read_text().splitlines()) == 2
    capsys.readouterr()
    assert ft.main(["quarantine", "list", "--store", str(store), "--today", "2026-12-05"]) == 0
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 1 and "2026-12-04" in out
