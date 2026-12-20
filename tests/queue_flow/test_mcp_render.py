import json
import re

import pytest

from claudekit.queue import checks
from claudekit.queue.mcp_render import fit, quote, reason
from claudekit.queue.store import StoreError
from queue_flow.helpers.mcp_driver import HOSTILE, hostile_entry, run_tool, seed

TRAILER = re.compile(r"^\+(\d+) more; narrow with repo/work_id/pr$")


def test_quote_strips_caps_and_escapes():
    q = quote("a\x1b[1m\nb\u202e\u00e9" + "z" * 100, 20)
    assert "\\u" in q and q.isascii() and "\n" not in q
    decoded = json.loads(q)
    assert len(decoded) <= 20 and not any(ord(c) < 32 for c in decoded)


def test_reason_oserror_is_class_name_only(tmp_path):
    exc = StoreError(tmp_path, f"unreadable: [Errno 21] {tmp_path}/x.json")
    exc.__cause__ = IsADirectoryError(21, "Is a directory")
    text = reason(exc)
    assert text == "read failed (IsADirectoryError)"
    assert "/" not in text and tmp_path.name not in text


def test_reason_corrupt_json_is_quoted(tmp_path):
    text = reason(StoreError(tmp_path, "corrupt JSON: Expecting value"))
    assert text.startswith('"corrupt JSON') and text.endswith('"')


def test_fit_everything_fits_is_plain_join():
    assert fit("h", ["a", "b"]) == "h\na\nb"


def _check(text, limit=2048):
    assert len(text.encode()) <= limit
    return text.split("\n")


def test_fit_truncates_whole_lines_with_exact_trailer():
    lines = [f"{i:03d}" + "x" * 97 for i in range(50)]
    out = _check(fit("head", lines))
    kept = out[1:-1]
    assert all(k in lines for k in kept)
    omitted = int(TRAILER.match(out[-1]).group(1))
    assert omitted == len(lines) - len(kept) > 0


@pytest.mark.parametrize("count,size", [(1000, 30), (12, 200)])
def test_fit_digit_boundaries(count, size):
    out = _check(fit("head", ["y" * size] * count))
    assert TRAILER.match(out[-1])


def test_fit_header_plus_first_line_over_budget():
    out = _check(fit("H" * 2000, ["L" * 200]))
    assert len(out) == 2 and out[1] == "+1 more; narrow with repo/work_id/pr"


def test_fit_header_alone_over_budget_is_cut():
    out = _check(fit("H" * 2050, ["line"]))
    assert TRAILER.match(out[-1]) and out[-1].startswith("+1 more")


def test_fit_sweep_invariants():
    for size in range(1, 401, 7):
        for count in range(1, 61, 3):
            lines = ["q" * size] * count
            out = _check(fit("head", lines))
            omitted = TRAILER.match(out[-1])
            total = len("\n".join(["head"] + lines))
            assert (omitted is not None) == (total > 2048)


def test_fit_flattens_non_ascii_and_newlines():
    out = _check(fit("h", ["caf\u00e9\nsecond"]))
    assert out == ["h", "caf? second"]


def test_hostile_text_is_quoted_data_in_every_tool(tmp_path):
    seed(tmp_path, "demo", hostile_entry())
    token = re.compile(r'"(?:[^"\\]|\\.)*"')
    calls = [("queue_status", {}), ("queue_mine", {"work_id": "w1"}),
             ("queue_needs_owner", {}), ("queue_pr", {"repo": "demo", "pr": 1})]
    for name, args in calls:
        text, err = run_tool(tmp_path, name, args)
        assert not err
        for line in text.split("\n"):
            for match in token.findall(line):
                value = json.loads(match)
                assert not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value)
            rest = token.sub("", line)
            assert all(32 <= ord(c) < 127 for c in rest)
            assert not any(w in rest for w in ("ZZHOSTILE", "Ignore", "\x1b"))
        if name == "queue_pr":
            assert len(text.split("\n")) == 6
            assert json.dumps(checks.clean_text(HOSTILE, 60)) in text
