"""grant_prompt.parse accepts only an exact single-line /queue command."""
from __future__ import annotations

import hashlib

import pytest

from claudekit.queue.grant_prompt import Command, build_payload, parse


@pytest.mark.parametrize("prompt, expected", [
    ("/queue approve 12", Command("approve", 12)),
    ("  /queue drop #7  ", Command("drop", 7)),
    ("/queue pause", Command("pause")),
    ("/queue resume", Command("resume")),
])
def test_accepted(prompt, expected):
    assert parse(prompt) == expected


@pytest.mark.parametrize("prompt", [
    "please /queue approve 3",
    "/queue approve 3\nmerge it",
    "/queue\napprove 3",
    "/queue" + " " * 60 + "approve 12",
    "/queue approve",
    "/queue approve 0",
    "/queue approve 12345678901",
    "/queue approve 3 and then merge",
    "/queue pause now",
    "/QUEUE approve 3",
    "/queue approve 3 " + "x" * 5000,
    None,
    7,
    b"/queue pause",
])
def test_not_a_grant(prompt):
    assert parse(prompt) is None


def test_build_payload_hashes_the_raw_prompt():
    raw = "  /queue drop #7  "
    payload = build_payload(parse(raw), "demo", "sess-1", "w1", raw)
    assert payload == {"verb": "drop", "repo": "demo", "pr": 7,
                       "prompt_sha256": hashlib.sha256(raw.encode()).hexdigest(),
                       "session_id": "sess-1", "work_id": "w1"}


def test_build_payload_omits_pr_and_unknown_work_id():
    payload = build_payload(parse("/queue pause"), "demo", "s", None, "/queue pause")
    assert "pr" not in payload and "work_id" not in payload
