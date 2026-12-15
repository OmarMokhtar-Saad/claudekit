"""flake_triage CLI `quarantine add/list` with fake runs, fixed date and tmp store."""

import hashlib
import json
import sys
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
    ft.main(_args(store), run=FakeRun([FAIL, PASS, PASS]), today=D1)
    ft.main(_args(store), run=FakeRun([FAIL, PASS, PASS]), today=D2)
    assert len(store.read_text().splitlines()) == 2
    capsys.readouterr()
    assert ft.main(["quarantine", "list", "--store", str(store), "--today", "2026-12-05"]) == 0
    out = capsys.readouterr().out
    assert len(out.splitlines()) == 1 and "2026-12-04" in out


def _log(tmp_path, text):
    p = tmp_path / "fail.log"
    p.write_bytes(text.encode())
    return p


def test_today_flag_rejected_on_add(tmp_path):
    store = tmp_path / "q.jsonl"
    with pytest.raises(SystemExit) as e:
        ft.main(_args(store, today="2099-01-01"), run=FakeRun([FAIL, PASS, PASS]))
    assert e.value.code == 2 and not store.exists()


def test_all_pass_without_failure_log_not_quarantined(tmp_path, capsys):
    store = tmp_path / "q.jsonl"
    assert ft.main(_args(store), run=FakeRun([PASS]), today=D1) == 2
    assert not store.exists() and "--failure-log" in capsys.readouterr().out


def test_all_pass_with_failing_log_is_recorded(tmp_path):
    store = tmp_path / "q.jsonl"
    text = "FAILED t::a - assert 1 == 2\n1 failed, 2 passed in 0.1s"
    log = _log(tmp_path, text)
    argv = _args(store, **{"failure-log": str(log)})
    assert ft.main(argv, run=FakeRun([PASS]), today=D1) == 0
    row = json.loads(store.read_text().splitlines()[0])
    assert row["failure_log_sha256"] == hashlib.sha256(text.encode()).hexdigest()


def test_all_pass_with_passing_log_rejected(tmp_path):
    store = tmp_path / "q.jsonl"
    log = _log(tmp_path, "3 passed in 0.1s")
    argv = _args(store, **{"failure-log": str(log)})
    assert ft.main(argv, run=FakeRun([PASS]), today=D1) == 2
    assert not store.exists()


def test_failing_log_for_another_test_rejected(tmp_path):
    store = tmp_path / "q.jsonl"
    log = _log(tmp_path, "FAILED t::other - x\n1 failed, 2 passed in 0.1s")
    argv = _args(store, **{"failure-log": str(log)})
    assert ft.main(argv, run=FakeRun([PASS]), today=D1) == 2
    assert not store.exists()


def test_bare_name_log_accepted_but_word_bounded(tmp_path):
    store = tmp_path / "q.jsonl"
    ok = _log(tmp_path, "FAILED tests/x.py::a - x\n1 failed in 0.1s")
    argv = _args(store, **{"test": "a", "failure-log": str(ok)})
    assert ft.main(argv, run=FakeRun([PASS]), today=D1) == 0
    store.unlink()
    bad = _log(tmp_path, "FAILED tests/x.py::a_other - x\n1 failed in 0.1s")
    argv = _args(store, **{"test": "a", "failure-log": str(bad)})
    assert ft.main(argv, run=FakeRun([PASS]), today=D1) == 2
    assert not store.exists()


def test_scripted_pass_command_not_quarantined(tmp_path):
    store = tmp_path / "q.jsonl"
    cmd = '%s -c "print(\'3 passed in 0.1s\')"' % sys.executable
    argv = _args(store)
    argv[argv.index("pytest -q")] = cmd
    assert ft.main(argv, today=D1) == 2
    assert not store.exists()


def test_slash_in_param_id_does_not_confuse_bare_name(tmp_path):
    store = tmp_path / "q.jsonl"
    log = _log(tmp_path, "FAILED tests/t.py::test_other[b] - x\n1 failed in 0.1s")
    argv = _args(store, **{"test": "tests/t.py::test_a[a/b]", "failure-log": str(log)})
    assert ft.main(argv, run=FakeRun([PASS]), today=D1) == 2
    assert not store.exists()


def test_list_rejects_a_bad_today_cleanly(tmp_path, capsys):
    """old: ValueError traceback, rc 1."""
    store = tmp_path / "q.jsonl"
    rc = ft.main(["quarantine", "list", "--store", str(store), "--today", "notadate"])
    assert rc == 2
    assert "--today" in capsys.readouterr().err
