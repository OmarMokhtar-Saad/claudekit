"""work id rules: validation, generation, resolution order, repo name, title."""
from __future__ import annotations

from pathlib import Path

import pytest

from claudekit.queue import workid
from tests.queue_flow.helpers.fakes import NOW


@pytest.mark.parametrize("value", ["w-20261220-abc123", "a.b_c-1", "x" * 64])
def test_valid_work_id_accepts(value):
    assert workid.valid_work_id(value)


@pytest.mark.parametrize("value", ["", "x" * 65, "a b", "../x", "a\n", ".", "..", None, 5])
def test_valid_work_id_rejects(value):
    assert not workid.valid_work_id(value)


def test_new_work_id_format():
    assert workid.new_work_id(NOW, lambda: "abcdef") == "w-20261220-abcdef"


@pytest.mark.parametrize("bad", ["xyz", "ABCDEF", "abcdeg", "abcdef0"])
def test_new_work_id_rejects_bad_rand(bad):
    with pytest.raises(ValueError):
        workid.new_work_id(NOW, lambda: bad)


def _resolve(env=None, adopted=None, existing=None):
    return workid.resolve(env or {}, adopted, existing, NOW, lambda: "abcdef")


def test_resolve_priority():
    assert _resolve({"CK_WORK_ID": "e1"}, "a1", "x1") == ("e1", "env")
    assert _resolve({}, "a1", "x1") == ("a1", "adopt")
    assert _resolve({}, None, "x1") == ("x1", "existing")
    assert _resolve() == ("w-20261220-abcdef", "new")


def test_resolve_skips_invalid_values():
    assert _resolve({"CK_WORK_ID": "bad id"}, "../x", "x1") == ("x1", "existing")
    assert _resolve({"CK_WORK_ID": ""}, "", "a b") == ("w-20261220-abcdef", "new")


@pytest.mark.parametrize("url,expected", [
    ("https://example.invalid/acme/demo.git", "demo"),
    ("git@example.invalid:acme/demo.git", "demo"),
    ("https://example.invalid/acme/demo/", "demo"),
    ("https://example.invalid/acme/demo", "demo"),
    (None, None),
    ("", None),
    ("https://example.invalid/acme/my repo.git", None),
    ("https://example.invalid/acme/..", None),
])
def test_repo_name(url, expected):
    assert workid.repo_name(Path("."), lambda cwd: url) == expected


def test_format_title():
    assert workid.format_title("demo", "w1", None) == "demo:w1"
    assert workid.format_title("demo", "w1", 7) == "demo:w1 #7"
    assert workid.format_title("de\nmo", "w\x001", 7) == "demo:w1 #7"
    assert len(workid.format_title("d" * 100, "w" * 64, 7)) == 120
