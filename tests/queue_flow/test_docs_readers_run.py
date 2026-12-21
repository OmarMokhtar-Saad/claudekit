"""Docs readers mode through the worker: argv, result marker and every fail-closed path."""
from __future__ import annotations

import pytest

from claudekit.queue.runner_docs_readers import READER_TESTS
from queue_flow.helpers.docs_rig import SHAPE, pytest_argv, run_batch

DOCS = [("M", "docs/a.md"), ("A", ".claude/plans/plan-x.md"), ("D", "docs/old.md")]
FULL = ["tests/"]


def full(rig):
    return [[rig.cfg.python, "-m", "pytest", *FULL, *SHAPE]]


def test_off_is_todays_behaviour(tmp_path):
    rig, body = run_batch(tmp_path, DOCS, enabled=False)
    assert pytest_argv(rig) == full(rig)
    assert "docs_readers_run" not in body
    assert not rig.exec.has("diff") and not rig.exec.has("fetch")


def test_all_docs_runs_only_the_readers(tmp_path):
    rig, body = run_batch(tmp_path, DOCS)
    assert pytest_argv(rig) == [[rig.cfg.python, "-m", "pytest", *READER_TESTS, *SHAPE]]
    assert body["docs_readers_run"] is True and body["exit"] == 0
    assert body["changed_files"] == [p for _, p in DOCS] and body["changed_count"] == 3
    assert body["reader_files"] == list(READER_TESTS)


def test_parallel_passes_use_the_reader_list(tmp_path):
    rig, body = run_batch(tmp_path, DOCS, extra={"suite_workers": 4})
    argvs = pytest_argv(rig)
    n = len(READER_TESTS)
    assert len(argvs) == 2 and all(a[3:3 + n] == list(READER_TESTS) for a in argvs)
    assert body["docs_readers_run"] is True


@pytest.mark.parametrize("pairs", [
    DOCS + [("M", "src/claudekit/queue/runner_work.py")],
    [("D", "src/claudekit/old.py")], [("A", "tests/test_new.py")], [("M", "README.md")],
    [("T", "docs/a.md")], [("M", "docs/../src/a.py")], [],
    [("M", f"docs/f{i}.md") for i in range(201)]])
def test_anything_else_is_the_full_suite(tmp_path, pairs):
    rig, body = run_batch(tmp_path, pairs)
    assert pytest_argv(rig) == full(rig)
    assert "docs_readers_run" not in body


@pytest.mark.parametrize("step", ["fetch", "merge-base", "diff"])
def test_git_error_is_the_full_suite(tmp_path, step):
    rig, body = run_batch(tmp_path, DOCS, fail=step)
    assert pytest_argv(rig) == full(rig)
    assert "docs_readers_run" not in body


def test_missing_reader_file_is_the_full_suite(tmp_path):
    rig, body = run_batch(tmp_path, DOCS, readers_present=False)
    assert pytest_argv(rig) == full(rig) and "docs_readers_run" not in body


def test_failing_kind_never_uses_readers(tmp_path):
    rig, body = run_batch(tmp_path, DOCS, kind="failing")
    assert pytest_argv(rig)[0][3:4] == ["tests/a.py::t"] and "docs_readers_run" not in body
    assert not rig.exec.has("diff")


def test_marker_keeps_the_oracle_fields(tmp_path):
    _, body = run_batch(tmp_path, DOCS)
    assert (body["exit"], body["failed_tests"], body["timed_out"], body["lost"],
            body["cancelled"]) == (0, [], False, False, False)
    assert isinstance(body["duration_s"], int)
