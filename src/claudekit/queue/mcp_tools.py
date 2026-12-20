"""The four read-only queue queries served over MCP, plus their specs and argument validation."""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from claudekit.queue.mcp_render import banner, fit, quote, reason, status_line
from claudekit.queue.schema_types import TERMINAL, Entry, Queue
from claudekit.queue.store import Store, StoreError

REPO_PATTERN = "^[A-Za-z0-9._-]{1,100}$"
_ANNOTATIONS = {
    "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False,
}


@dataclass(frozen=True)
class Context:
    store: Store
    is_mirror: bool


class ToolError(Exception):
    """A tool-level error the model can read (rendered with isError true)."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str
    description: str
    input_schema: dict
    run: Callable[[Context, dict], str]


def validate(schema: dict, args: object, name: str = "arguments") -> Optional[str]:
    """Check ``args`` against the schema keywords this server uses; never echo the value."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(args, dict):
            return f"{name}: must be an object"
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in args:
                return f"{key}: required"
        for key, value in args.items():
            if key not in props:
                if schema.get("additionalProperties") is False:
                    return "unknown argument"
                continue
            problem = validate(props[key], value, key)
            if problem:
                return problem
        return None
    if kind == "string":
        if not isinstance(args, str):
            return f"{name}: must be a string"
        if len(args) < schema.get("minLength", 0):
            return f"{name}: too short"
        if len(args) > schema.get("maxLength", 1 << 30):
            return f"{name}: too long"
        if "pattern" in schema and re.search(schema["pattern"], args) is None:
            return f"{name}: does not match pattern"
        return None
    if kind == "integer":
        if isinstance(args, bool) or not isinstance(args, int):
            return f"{name}: must be an integer"
        if args < schema.get("minimum", args):
            return f"{name}: below minimum"
    return None


def _is_open(e: Entry) -> bool:
    return e.state not in TERMINAL


def _load(ctx: Context, repo: str) -> Queue:
    try:
        return ctx.store.load(repo)
    except StoreError as exc:
        raise ToolError(f"{repo} unreadable {reason(exc)}") from exc


def _queues(ctx: Context, repo: Optional[str]) -> Tuple[List[Tuple[str, Queue]], List[str]]:
    """Loaded queues plus one `unreadable` line per bad repo (aggregate calls only)."""
    if repo:
        return [(repo, _load(ctx, repo))], []
    good: List[Tuple[str, Queue]] = []
    bad: List[str] = []
    for name in ctx.store.repos():
        try:
            good.append((name, ctx.store.load(name)))
        except StoreError as exc:
            bad.append(f"{name} unreadable {reason(exc)}")
    return good, bad


def _last(e: Entry) -> List[str]:
    if not e.events:
        return []
    ev = e.events[-1]
    return [f"  last: {ev.id} {ev.state} {quote(ev.note, 80)}"]


def _summary(name: str, q: Queue) -> str:
    states = [e.state for e in q.entries]
    median = q.stats.median_suite_s
    return (f"repo={name} paused={str(q.paused).lower()} open={sum(map(_is_open, q.entries))} "
            f"ready={states.count('ready')} "
            f"testing={states.count('testing') + states.count('bisecting')} "
            f"failed={states.count('failed')} "
            f"median_suite_s={'null' if median is None else median}")


def _by_age(entries: List[Entry]) -> List[Entry]:
    return sorted(entries, key=lambda e: (e.enqueued_at, e.pr))


def _status(ctx: Context, args: dict) -> str:
    queues, bad = _queues(ctx, args.get("repo"))
    header = [banner()]
    if ctx.is_mirror:
        stamps = [q.stats.mirror_at for _, q in queues if q.stats.mirror_at]
        header.append(f"mirror_at={quote(min(stamps) if stamps else 'unknown', 40)}")
    lines = list(bad)
    for name, q in queues:
        lines.append(_summary(name, q))
        lines += [status_line(name, e) for e in _by_age([e for e in q.entries if _is_open(e)])]
    return fit("\n".join(header), lines or ["queue empty"])


def _mine(ctx: Context, args: dict) -> str:
    queues, bad = _queues(ctx, None)
    found = [(n, e) for n, q in queues for e in q.entries if e.work_id == args["work_id"]]
    found.sort(key=lambda t: (not _is_open(t[1]), t[1].pr))
    lines = list(bad)
    for name, e in found:
        lines += [status_line(name, e)] + _last(e)
    return fit(banner(), lines or ["no entries for this work_id"])


def _why(e: Entry) -> Optional[str]:
    if e.state == "failed":
        return "failed"
    if "needs-owner" in e.labels:
        return "label"
    if e.over_20min and _is_open(e):
        return "over_20min"
    if e.attempts >= 3 and (_is_open(e) or e.state == "failed"):
        return "attempts"
    return None


def _needs_owner(ctx: Context, args: dict) -> str:
    queues, bad = _queues(ctx, None)
    lines = list(bad)
    for name, q in queues:
        for e in _by_age(q.entries):
            why = _why(e)
            if why:
                extra = f" reason={quote(e.failure_reason or '', 80)}" if why == "failed" else ""
                lines.append(f"{status_line(name, e)} why={why}{extra}")
    header = [banner()]
    paused = [n for n, q in queues if q.paused]
    if paused:
        shown = ", ".join(quote(n, 100) for n in paused[:3])
        more = f", +{len(paused) - 3}" if len(paused) > 3 else ""
        header.append(f"paused repos: {shown}{more}")
    return fit("\n".join(header), lines or ["nothing needs the owner"])


def _pr(ctx: Context, args: dict) -> str:
    q = _load(ctx, args["repo"])
    e = next((x for x in q.entries if x.pr == args["pr"]), None)
    if e is None:
        return fit(banner(), ["not in queue"])
    labels = ", ".join(quote(x, 40) for x in e.labels[:5])
    more = f", +{len(e.labels) - 5}" if len(e.labels) > 5 else ""
    lines = [
        status_line(args["repo"], e),
        f"head={e.head_sha} base={quote(e.base, 100)} author={quote(e.author, 40)} "
        f"attempts={e.attempts} batch={quote(e.batch_id, 100) if e.batch_id else '-'} "
        f"machine={e.machine}",
        f"labels={labels}{more}",
    ]
    if e.state == "failed":
        tests = ", ".join(quote(x, 60) for x in e.failed_tests[:5])
        extra = f", +{len(e.failed_tests) - 5}" if len(e.failed_tests) > 5 else ""
        lines.append(f"failure={quote(e.failure_reason or '', 120)} tests={tests}{extra}")
    lines += [f"ev {v.id} {quote(v.at, 40)} {v.state} {quote(v.note, 80)}" for v in e.events[-5:]]
    return fit(banner(), lines)


def _obj(props: Dict[str, dict], required: Optional[List[str]] = None) -> dict:
    schema: dict = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


def tool_specs() -> List[ToolSpec]:
    repo = {"type": "string", "pattern": REPO_PATTERN}
    return [
        ToolSpec("queue_status", "Queue status",
                 "Read-only. Per-repo queue summary and open PRs, optionally for one repo.",
                 _obj({"repo": repo}), _status),
        ToolSpec("queue_mine", "My queue entries",
                 "Read-only. PRs in the queue that belong to one work id.",
                 _obj({"work_id": {"type": "string", "minLength": 1, "maxLength": 100}},
                      ["work_id"]), _mine),
        ToolSpec("queue_needs_owner", "Needs owner",
                 "Read-only. PRs that need the owner: failed, flagged, slow or retried.",
                 _obj({}), _needs_owner),
        ToolSpec("queue_pr", "One PR",
                 "Read-only. One queued PR with its details and last events.",
                 _obj({"repo": repo, "pr": {"type": "integer", "minimum": 1}},
                      ["repo", "pr"]), _pr),
    ]


def describe(spec: ToolSpec) -> dict:
    return {"name": spec.name, "title": spec.title, "description": spec.description,
            "inputSchema": spec.input_schema, "annotations": dict(_ANNOTATIONS)}


def call(ctx: Context, spec: ToolSpec, args: dict) -> Tuple[str, bool]:
    """Validate and run one tool; returns (text, is_error). Never raises."""
    problem = validate(spec.input_schema, args)
    if problem:
        return problem, True
    try:
        return spec.run(ctx, args), False
    except ToolError as exc:
        return fit(banner(), [str(exc)]), True
    except Exception as exc:  # noqa: BLE001 - a tool bug must not kill the server loop
        print(f"ck-queue: tool {spec.name} failed: {exc!r}", file=sys.stderr)
        return f"internal error: {type(exc).__name__}", True
