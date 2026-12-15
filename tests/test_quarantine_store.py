"""quarantine_store: expiry, dedup, list output, validation (today injected)."""

import io
import json
from datetime import date, timedelta

import pytest
from helpers_outcome import load_script

qs = load_script("quarantine_store")
TODAY = date(2026, 12, 13)


def _row(test, days_ago, owner="o"):
    return json.dumps({"test": test, "owner": owner, "ticket": "https://x.io/1",
                       "date": (TODAY - timedelta(days=days_ago)).isoformat(),
                       "verdict": "flake", "runs": []})


def _list(tmp_path, *lines):
    p = tmp_path / "q.jsonl"
    if lines:
        p.write_text("\n".join(lines) + "\n")
    out, err = io.StringIO(), io.StringIO()
    rc = qs.list_entries(p, TODAY, out, err)
    return rc, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("age,rc", [(31, 1), (30, 0), (29, 0)])
def test_expiry_boundary(tmp_path, age, rc):
    got, out, _ = _list(tmp_path, _row("t", age))
    assert got == rc and ("EXPIRED" in out) == bool(rc)


def test_dedup_newest_row_wins(tmp_path):
    rc, out, _ = _list(tmp_path, _row("t", 40), _row("t", 5))
    assert rc == 0 and len(out.splitlines()) == 1
    rc, out, _ = _list(tmp_path, _row("t", 5), _row("t", 40))
    assert rc == 0 and "EXPIRED" not in out  # newest is the 5-day row, order irrelevant


def test_old_only_row_expired_even_after_newer_other_test(tmp_path):
    rc, out, _ = _list(tmp_path, _row("a", 40), _row("b", 1))
    assert rc == 1 and out.count("EXPIRED") == 1


def test_same_date_later_line_wins(tmp_path):
    _, out, _ = _list(tmp_path, _row("t", 2, "first"), _row("t", 2, "second"))
    assert "second" in out and "first" not in out


def test_empty_and_missing_store(tmp_path):
    assert _list(tmp_path)[:2] == (0, "no quarantine entries\n")


def test_malformed_line_skipped(tmp_path):
    rc, out, err = _list(tmp_path, _row("t", 1), "{not json")
    assert rc == 0 and out.count("\n") == 1
    assert "1 malformed line(s) skipped" in err


@pytest.mark.parametrize("owner,ticket", [
    ("", "https://x.io/1"), ("  ", "https://x.io/1"), ("o", ""),
    ("o", "http://x"), ("o", "https://"), ("o", "ftp://x"),
])
def test_validate_entry_rejects(owner, ticket):
    with pytest.raises(ValueError):
        qs.validate_entry("t::a", owner, ticket)


def test_validate_entry_accepts():
    qs.validate_entry("t::a", "alice", "https://tracker.example/T-1")


def _new_row(test):
    return {"test": test, "owner": "o", "ticket": "https://x.io/1",
            "date": TODAY.isoformat(), "verdict": "flake", "runs": []}


def test_append_after_unterminated_row_keeps_both_rows(tmp_path):
    """old: the two rows fused into one malformed line."""
    p = tmp_path / "q.jsonl"
    p.write_text(_row("first", 1))  # no trailing newline: hand edit or interrupted write
    qs.append_row(p, _new_row("second"))
    rows, bad = qs.read_rows(p)
    assert [r["test"] for r in rows] == ["first", "second"] and bad == 0
    out = io.StringIO()
    qs.list_entries(p, TODAY, out, io.StringIO())
    assert "first" in out.getvalue() and "second" in out.getvalue()


def test_append_adds_no_blank_line_when_not_needed(tmp_path):
    p = tmp_path / "q.jsonl"
    qs.append_row(p, _new_row("a"))  # missing file
    qs.append_row(p, _new_row("b"))  # terminated file
    text = p.read_text()
    assert not text.startswith("\n") and "\n\n" not in text and text.count("\n") == 2
    p.write_text("")  # empty file
    qs.append_row(p, _new_row("c"))
    assert p.read_text().count("\n") == 1 and not p.read_text().startswith("\n")
