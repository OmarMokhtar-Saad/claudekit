"""Plain dataclass types of the queue file (version 1) and their constants."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

STATES = ("queued", "ready", "testing", "bisecting", "merged", "failed", "cancelled", "removed")
TERMINAL = ("merged", "failed", "cancelled", "removed")
BATCH_STATES = (
    "building", "testing", "bisecting", "green", "red", "landed", "would_land", "cancelled",
)
MACHINES = ("pro", "air")
VERSION = 1

# Required keys = the blueprint fields that have no default. Dataclass fields with defaults
# cannot precede fields without them (py3.9 has no kw_only), so these tuples are explicit.
QUEUE_REQUIRED = ("repo", "entries", "batches", "stats")
ENTRY_REQUIRED = (
    "pr", "title", "author", "head_sha", "base", "work_id", "machine", "state", "labels",
    "ready_at", "enqueued_at", "merged_at", "batch_id", "position", "eta_s",
    "failure_reason", "failed_tests", "events",
)
EVENT_REQUIRED = ("id", "at", "state", "note")
BATCH_REQUIRED = (
    "id", "base_sha", "staging_sha", "members", "state", "nonce", "started_at", "finished_at",
    "worktree",
)
STATS_REQUIRED: tuple = ()


@dataclass
class Event:
    id: int
    at: str
    state: str
    note: str


@dataclass
class Entry:
    pr: int
    title: str
    author: str
    head_sha: str
    base: str
    work_id: str
    machine: str
    state: str = "queued"
    labels: List[str] = field(default_factory=list)
    ready_at: Optional[str] = None
    enqueued_at: str = ""
    merged_at: Optional[str] = None
    batch_id: Optional[str] = None
    position: Optional[int] = None
    eta_s: Optional[int] = None
    attempts: int = 0
    failure_reason: Optional[str] = None
    failed_tests: List[str] = field(default_factory=list)
    over_20min: bool = False
    events: List[Event] = field(default_factory=list)
    approved_sha: Optional[str] = None  # the commit the owner approved (typed /queue approve)
    recheck: bool = False  # True = this head has not passed the diff checks


@dataclass
class Batch:
    id: str
    base_sha: str
    staging_sha: str
    members: List[dict]
    state: str
    nonce: str
    started_at: str
    worktree: str
    finished_at: Optional[str] = None
    created_by: str = "dispatcher"
    waived: List[str] = field(default_factory=list)
    flaky: List[str] = field(default_factory=list)


@dataclass
class Stats:
    median_suite_s: Optional[int] = None
    setup_s: int = 0
    red_rate_last20: float = 0.0
    batches_total: int = 0
    over_20min_total: int = 0
    last_tick_at: Optional[str] = None
    pro_reachable_at: Optional[str] = None
    mirror_at: Optional[str] = None


@dataclass
class Queue:
    repo: str
    version: int = VERSION
    trunk: str = "main"
    paused: bool = False
    next_event_id: int = 1
    entries: List[Entry] = field(default_factory=list)
    batches: List[Batch] = field(default_factory=list)
    stats: Stats = field(default_factory=Stats)
    outage: Optional[dict] = None  # runner check / outage pause; None = healthy
    actions_down_at: Optional[str] = None  # GitHub Actions last seen unhealthy
