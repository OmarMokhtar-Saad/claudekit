"""Entries and CI facts for the look-ahead tests."""
from __future__ import annotations

from claudekit.queue.forge_ci import CiFacts
from claudekit.queue.schema_types import Entry
from tests.queue_flow.helpers.fakes import make_entry


def sha_of(pr: int) -> str:
    return f"{pr:x}" * 40


def ready(pr: int) -> Entry:
    return make_entry(pr=pr, head_sha=sha_of(pr), state="ready",
                      ready_at=f"2026-12-20T12:0{pr}:00Z")


def red(*names: str) -> CiFacts:
    return CiFacts("failed", names)
