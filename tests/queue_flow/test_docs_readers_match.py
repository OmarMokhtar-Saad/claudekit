"""Docs readers mode: path matcher, config opt-in and the diff parser (no git, no suite)."""
from __future__ import annotations

import json

import pytest

from claudekit.queue import runner_config
from claudekit.queue.runner_docs import DocsOnly, glob_regex, parse_diff
from claudekit.queue.runner_docs_readers import READER_TESTS, VETTED_GLOBS
from queue_flow.helpers.runner_fakes import make_runner


def matcher(tmp_path, enabled=True):
    rig = make_runner(tmp_path, docs_only_readers=enabled)
    return DocsOnly(rig.exec, rig.cfg)


@pytest.mark.parametrize("path", [
    "docs/a.md", "docs/queue-flow/INSTALL.md", ".claude/plans/plan-x.md",
    ".claude/plans/archive/plan-old.md"])
def test_doc_paths_match(tmp_path, path):
    assert matcher(tmp_path).matches(path)


@pytest.mark.parametrize("path", [
    "src/claudekit/a.py", "tests/test_x.py", "docs", "docsx/a.md", "x/docs/a.md",
    ".claude/plansx/a.md", ".claude/hooks/a.sh", "docs/../src/a.py", "/docs/a.md", "",
    "README.md", ".claude/agents/reviewer.md"])
def test_non_doc_paths_do_not_match(tmp_path, path):
    assert not matcher(tmp_path).matches(path)


def test_off_matches_nothing(tmp_path):
    assert not matcher(tmp_path, enabled=False).matches("docs/a.md")


def test_glob_star_rules():
    assert glob_regex("a/*.md").fullmatch("a/b.md")
    assert not glob_regex("a/*.md").fullmatch("a/b/c.md")
    assert glob_regex("a/**").fullmatch("a/b/c.md")


def test_parse_diff():
    assert parse_diff("M\0docs/a.md\0A\0docs/b.md\0") == [("M", "docs/a.md"), ("A", "docs/b.md")]
    assert parse_diff("") is None and parse_diff("M\0") is None


def write_cfg(tmp_path, **extra):
    data = {"repo_dir": str(tmp_path / "r"), "worktree_parent": str(tmp_path / "w"),
            "root": str(tmp_path / "x")}
    data.update(extra)
    path = tmp_path / "c.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_config_defaults_off_main(tmp_path):
    cfg = runner_config.load(write_cfg(tmp_path))
    assert cfg.docs_only_readers is False and cfg.docs_only_trunk == "main"


@pytest.mark.parametrize("extra", [{"docs_only_readers": "yes"}, {"docs_only_readers": 1},
                                   {"docs_only_trunk": "a b"}, {"docs_only_globs": ["**"]}])
def test_config_rejects_bad_values(tmp_path, extra):
    with pytest.raises(runner_config.ConfigError):
        runner_config.load(write_cfg(tmp_path, **extra))


def test_vetted_constants_are_sane():
    assert VETTED_GLOBS and all(g.endswith("/**") and not g.startswith("*") for g in VETTED_GLOBS)
    assert READER_TESTS and len(set(READER_TESTS)) == len(READER_TESTS)
    assert all(t.startswith("tests/") and t.split("::")[0].endswith(".py") for t in READER_TESTS)
