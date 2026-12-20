"""The one trust boundary: SSH_ORIGINAL_COMMAND parsing."""
from __future__ import annotations

import os
import random
import re

import pytest

from claudekit.queue import runner_args
from claudekit.queue.runner_args import ArgError, Command, parse
from queue_flow.helpers.runner_fakes import BATCH, NONCE, SHA, valid_cmds

S = f"start {BATCH} {SHA} {NONCE}"


def test_valid_verbs_parse():
    cmds = valid_cmds()
    assert parse(cmds["start"]) == Command("start", BATCH, SHA, NONCE, ())
    assert parse(cmds["status"]) == Command("status", BATCH)
    assert parse(cmds["cancel"]) == Command("cancel", BATCH)
    assert parse(cmds["failing"]).tests == ("tests/a.py::t", "tests/b.py")


def test_duplicate_ids_are_dropped_in_order():
    raw = f"failing {BATCH} {SHA} {NONCE} tests/a.py tests/b.py tests/a.py"
    assert parse(raw).tests == ("tests/a.py", "tests/b.py")


def test_parametrized_ids_accepted():
    raw = f"failing {BATCH} {SHA} {NONCE} tests/a.py::T::test_x[a-b.5,y=1]"
    assert parse(raw).tests == ("tests/a.py::T::test_x[a-b.5,y=1]",)


def _f(ids: str) -> str:
    return f"failing {BATCH} {SHA} {NONCE} {ids}"


HOSTILE = [
    (None, "empty"), ("", "empty"), ("a" * 4097, "too_long"),
    (S + "\n", "bad_chars"), (S.replace(" ", "\t", 1), "bad_chars"), (S + "\x00", "bad_chars"),
    (S + "\x1b", "bad_chars"), (S + "\u00e9", "bad_chars"),
    ("\udcff", "bad_chars"), (S[:-3] + "\udc80" + S[-2:], "bad_chars"), (S + "\ud800", "bad_chars"),
    (os.fsdecode(b"start \xff"), "bad_chars"),
    (f"start  {BATCH} {SHA} {NONCE}", "bad_spacing"), (" " + S, "bad_spacing"),
    (S + " ", "bad_spacing"),
    ("ls", "bad_verb"), (S.upper(), "bad_verb"), ("start", "bad_arity"), (S + " x", "bad_arity"),
    (f"status {BATCH} x", "bad_arity"), (f"failing {BATCH} {SHA} {NONCE}", "bad_test_id"),
    (S.replace(SHA, SHA.upper()), "bad_sha"), (S.replace(SHA, SHA[:39]), "bad_sha"),
    (S.replace(SHA, SHA + "a"), "bad_sha"), (S.replace(SHA, "a" * 40 + "\n"), "bad_chars"),
    (S.replace(NONCE, NONCE[:31]), "bad_nonce"), (S.replace(NONCE, NONCE + "c"), "bad_nonce"),
    (S.replace(BATCH, "b-2026122-abcdef"), "bad_batch_id"),
    (S.replace(BATCH, "b-20261220-ABCDEF"), "bad_batch_id"),
    (S.replace(NONCE, "$(id)"), "bad_nonce"), (S.replace(NONCE, "a;b"), "bad_nonce"),
    (S.replace(NONCE, "`id`"), "bad_nonce"), (S.replace(NONCE, "a|b"), "bad_nonce"),
    (S.replace(NONCE, "a&&b"), "bad_nonce"), (S.replace(NONCE, ">x"), "bad_nonce"),
    (_f("/etc/passwd"), "bad_test_id"), (_f("tests/../x.py"), "bad_test_id"),
    (_f("tests/a//b.py"), "bad_test_id"), (_f("tests/a.txt"), "bad_test_id"),
    (_f("tests/a.py::t;rm"), "bad_test_id"), (_f("tests/a.py::t x"), "bad_test_id"),
    (_f(" ".join(f"tests/t{i}.py" for i in range(51))), "too_many_tests"),
]


@pytest.mark.parametrize("raw,reason", [(r, c) for r, c in HOSTILE if c])
def test_hostile_input_is_refused_with_its_reason(raw, reason):
    with pytest.raises(ArgError) as exc:
        parse(raw)
    assert exc.value.reason == reason


@pytest.mark.parametrize("seg", [".", "..", "T::..", "...", "", "::x", "-x", "1x", "T::"])
def test_bad_double_colon_segments(seg):
    with pytest.raises(ArgError) as exc:
        parse(_f("tests/a.py::" + seg))
    assert exc.value.reason == "bad_test_id"


def test_is_sha_is_a_fullmatch_not_dollar_anchored():
    assert runner_args.is_sha("a" * 40)
    assert not runner_args.is_sha("a" * 40 + "\n")


def test_generated_strings_never_slip_through():
    rng, alphabet = random.Random(7), list(" abcdef0123456789-_./:[],=+;$`\n\udcff") + ["b-", "tests/"]
    safe = re.compile(r"[0-9a-zA-Z_./:\[\],=+-]*")
    for _ in range(300):
        raw = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        raw = rng.choice(["start ", "failing ", "status ", ""]) + raw
        try:
            cmd = parse(raw)
        except ArgError:
            continue
        fields = [cmd.batch_id, cmd.sha or "", cmd.nonce or "", *cmd.tests]
        assert all(safe.fullmatch(f) for f in fields)
