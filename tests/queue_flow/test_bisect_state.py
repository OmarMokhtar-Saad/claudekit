"""bisect_state: deterministic ids, test fitting, atomic sidecar store."""
from __future__ import annotations

import pytest

from claudekit.queue import runner_args
from claudekit.queue.bisect_state import BisectState, StateStore, derive, fit_tests, probe_id

PARENT = "b-20261220-abc123"


def test_derive_deterministic_and_valid_nonce():
    assert derive("s", "rerun1") == derive("s", "rerun1")
    assert derive("s", "rerun1") != derive("s", "rerun2")
    assert derive("s", "x") != derive("t", "x")
    assert runner_args.is_nonce(derive("s", "x"))


def test_probe_id_valid_and_stable():
    ids = {probe_id(PARENT, k, t) for k in range(1, 6) for t in range(1, 6)}
    assert len(ids) == 25
    assert all(runner_args.is_batch_id(i) for i in ids)
    assert probe_id(PARENT, 2, 1) == probe_id(PARENT, 2, 1)
    assert probe_id(PARENT, 2, 1).startswith("b-20261220-")


def test_fit_tests_caps_count():
    tests = [f"tests/test_a.py::t{i}" for i in range(80)]
    assert fit_tests(tests, 100) == tests[:50]


def test_fit_tests_caps_total_length():
    tests = [f"tests/test_{i:03d}.py::" + "x" * 150 for i in range(50)]
    head = len(f"failing {PARENT} {'a' * 40} {'b' * 32} ")
    kept = fit_tests(tests, head)
    assert 0 < len(kept) < 50
    assert head + len(" ".join(kept)) <= runner_args.MAX_RAW
    assert head + len(" ".join(tests[:len(kept) + 1])) > runner_args.MAX_RAW


def test_fit_tests_empty_and_oversized_head():
    assert fit_tests([], 10) == []
    assert fit_tests(["tests/a.py"], 5000) == []


def test_round_trip(tmp_path):
    store = StateStore(tmp_path / "bisect")
    state = BisectState(PARENT, tests=["tests/a.py::t"], phase="prefix", step=2, reruns=[1],
                        started=True, build_try=3, probe_sha="c" * 40, fresh_at="x")
    store.save(state)
    assert store.load(PARENT) == state
    assert not list((tmp_path / "bisect").glob("*.tmp"))
    store.delete(PARENT)
    assert store.load(PARENT) is None
    store.delete(PARENT)


@pytest.mark.parametrize("content", ["{not json", "[]", '{"batch_id": "x", "bogus": 1}',
                                     '{"batch_id": "b-20261220-ffffff"}', "x" * 70000])
def test_corrupt_or_oversized_returns_none(tmp_path, content):
    store = StateStore(tmp_path)
    (tmp_path / f"{PARENT}.json").write_text(content)
    assert store.load(PARENT) is None


def test_missing_file_returns_none(tmp_path):
    assert StateStore(tmp_path).load(PARENT) is None


@pytest.mark.parametrize("bad", ["../evil", "b-20261220-ABCDEF", "", "b-20261220-abc123/../x"])
def test_path_traversal_refused(tmp_path, bad):
    store = StateStore(tmp_path / "s")
    for call in (lambda: store.load(bad), lambda: store.save(BisectState(bad)),
                 lambda: store.delete(bad)):
        with pytest.raises(ValueError):
            call()
    assert not (tmp_path / "evil.json").exists()


def test_bisect_module_does_not_shadow_stdlib():
    import importlib

    import claudekit.queue.bisect  # noqa: F401

    assert hasattr(importlib.import_module("bisect"), "bisect_left")
