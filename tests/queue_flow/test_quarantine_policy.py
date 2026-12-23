"""Quarantine policy: apply(), the list loader, and mutation proofs."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

from claudekit.queue import quarantine as q

TODAY = date(2026, 12, 23)
A, B = "tests/t.py::test_a", "tests/t.py::test_b"


def red(failed, **kw):
    body = {"exit": 1, "failed_tests": list(failed), "failures_accounted": True}
    return dict(body, **kw)


def entry(test=A, reason="load timeout", added="2026-12-23", expires="2027-01-06"):
    return {"test": test, "reason": reason, "added": added, "expires": expires}


def write(tmp_path, entries, version=1, mode=0o600, text=None):
    path = tmp_path / "list.json"
    doc = {"version": version, "repos": {"kit": entries}}
    path.write_text(json.dumps(doc) if text is None else text, encoding="utf-8")
    os.chmod(path, mode)
    return path


def test_only_quarantined_failure_goes_green():
    out = q.apply(red([A]), frozenset([A]))
    assert (out["exit"], out["raw_exit"], out["failed_tests"]) == (0, 1, [])
    assert out["quarantined_failed"] == [A]


def test_mixed_failure_stays_red_with_blocking_only():
    out = q.apply(red([A, B]), frozenset([A]))
    assert (out["exit"], out["failed_tests"], out["quarantined_failed"]) == (1, [B], [A])
    assert "raw_exit" not in out


@pytest.mark.parametrize("result", [
    red([A], failures_accounted=False),
    red([A], failures_accounted="true"),
    {"exit": 1, "failed_tests": [A]},
    red([]),
    red([A], exit=124),
    red([A], exit=125),
    red([B]),
    *[red([A], **{flag: True}) for flag in q.BLOCKERS],
])
def test_unchanged(result):
    assert q.apply(result, frozenset([A])) == result


def test_incoming_waiver_keys_are_dropped():
    forged = red([B], quarantined_failed=[B], raw_exit=1)
    assert q.apply(forged, frozenset([A])) == red([B])


def test_missing_file_and_absent_repo_are_empty(tmp_path):
    empty = q.Listing(frozenset(), (), None)
    assert q.load(tmp_path / "none.json", "kit", TODAY) == empty
    assert q.load(write(tmp_path, [entry()]), "other", TODAY) == empty


def test_active_window(tmp_path):
    rows = [entry(A), entry(B, added="2026-12-01", expires="2026-12-15"),
            entry(A + "2", added="2026-12-24")]
    got = q.load(write(tmp_path, rows), "kit", TODAY)
    assert (got.active, got.entries, got.error) == (frozenset([A]), tuple(rows), None)
    assert q.load(write(tmp_path, [entry()]), "kit", date(2027, 1, 6)).active == {A}
    assert q.load(write(tmp_path, [entry()]), "kit", date(2027, 1, 7)).active == frozenset()


@pytest.mark.parametrize("bad", [
    entry(expires="2027-01-07"),  # 15 days
    entry(expires="2026-12-22"),
    entry(added="20261223"),
    entry(test="tests/t.py"),
    entry(test="checks:lint"),
    entry(test="src/t.py::test_a"),
    entry(reason=""),
    entry(reason="x" * 201),
    entry(reason="line\nbreak"),
    entry(reason="caf\u00e9"),
    dict(entry(), extra="1"),
    dict(entry(), reason=1),
    "not-a-dict",
    entry(B),  # duplicate of the first row
])
def test_one_invalid_entry_ignores_the_list(tmp_path, bad):
    got = q.load(write(tmp_path, [entry(B), bad]), "kit", TODAY)
    assert got == q.Listing(frozenset(), (), "bad_entry:1")


@pytest.mark.parametrize("kwargs,code", [
    (dict(entries=[entry(A + str(i)) for i in range(6)]), "over_cap"),
    (dict(entries=[entry(A + str(i)) for i in range(5)]
          + [entry(B, added="2026-12-01", expires="2026-12-15")]), "over_cap"),
    (dict(entries=[entry()], mode=0o666), "bad_mode"),
    (dict(entries=[entry()], mode=0o620), "bad_mode"),
    (dict(entries=[], text="{nope"), "bad_json"),
    (dict(entries=[], text="[" * 60000), "bad_json"),
    (dict(entries=[], text="[]"), "bad_json"),
    (dict(entries={}), "bad_json"),
    (dict(entries=[], version=2), "bad_version"),
    (dict(entries=[], version=True), "bad_version"),
    (dict(entries=[], text=" " * (64 * 1024 + 1)), "too_large"),
])
def test_bad_file(tmp_path, kwargs, code):
    got = q.load(write(tmp_path, **kwargs), "kit", TODAY)
    assert got == q.Listing(frozenset(), (), code)


def test_symlink_directory_and_other_owner(tmp_path, monkeypatch):
    real = write(tmp_path, [entry()])
    link = tmp_path / "link.json"
    link.symlink_to(real)
    assert q.load(link, "kit", TODAY).error == "not_regular"
    assert q.load(tmp_path, "kit", TODAY).error == "not_regular"
    uid = os.geteuid()
    monkeypatch.setattr(q.os, "geteuid", lambda: uid + 1)
    assert q.load(real, "kit", TODAY).error == "bad_owner"


def mutant(monkeypatch, original, replacement):
    source = Path(q.__file__).read_text(encoding="utf-8")
    assert original in source, "mutation target moved: the proof would be vacuous"
    spec = importlib.util.spec_from_loader("quarantine_mutant", loader=None)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    exec(compile(source.replace(original, replacement), spec.name, "exec"), module.__dict__)
    return module


@pytest.mark.parametrize("original,replacement,result", [
    ("blocking = [t for t in failed if t not in active]", "blocking = []", red([A, B])),
    ('and result.get("failures_accounted") is True', "", red([A], failures_accounted=False)),
])
def test_mutant_flips(monkeypatch, original, replacement, result):
    assert q.apply(result, frozenset([A]))["exit"] == 1
    assert mutant(monkeypatch, original, replacement).apply(result, frozenset([A]))["exit"] == 0
