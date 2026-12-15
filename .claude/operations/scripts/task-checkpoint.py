#!/usr/bin/env python3
"""Crash-safe, resumable long tasks: a per-task step ledger bound to git HEAD (stdlib, py3.9).

State: `.claude/state/tasks/<slug>.json` (git-ignored), written only through
`atomic_io.locked_update`. Subcommands: start, step, stop, done, resume, verify, list.

Exit: 0 ok; 2 usage/unknown/duplicate/corrupt/lock busy; 3 planned stop; 4 failed prereq;
5 bad slug or work root; 7 verify found no checkpoint at HEAD (advisory).
Prereq specs are parsed, never executed. Tests only: CK_TASK_NOW, CK_TASK_BOOT_EPOCH.
"""
import argparse
import json
import math
import os
import re
import shutil
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atomic_io import locked_update  # noqa: E402
from task_shape import shape_ok  # noqa: E402
from task_sysinfo import _git, git_head  # noqa: E402
from task_sysinfo import boot_epoch as _boot_epoch

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
BAD_ROOTS = ("/tmp", "/private/tmp", "/dev/shm", "/private/var/tmp")  # nosec B108 - refusal list, never written to
Task = Dict[str, Any]


class CkError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def now() -> int:
    raw = os.environ.get("CK_TASK_NOW")
    return int(float(raw)) if raw else int(time.time())


def project_root() -> str:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return env
    out = _git(os.getcwd(), "rev-parse", "--show-toplevel")
    return out or os.getcwd()


def tasks_dir(root: str) -> str:
    return os.path.join(root, ".claude", "state", "tasks")


def task_path(root: str, slug: str) -> str:
    if not SLUG_RE.match(slug) or ".." in slug:
        raise CkError(5, f"bad slug: {slug!r}")
    base = os.path.realpath(tasks_dir(root))
    path = os.path.join(tasks_dir(root), slug + ".json")
    if not os.path.realpath(path).startswith(base + os.sep):
        raise CkError(5, f"slug resolves outside the task store: {slug!r}")
    return path


def parse(text: str, path: str) -> Task:
    try:
        task = json.loads(text)
    except ValueError:
        task = None
    if not isinstance(task, dict) or task.get("schema") != 1 or not shape_ok(task):
        raise CkError(2, f"corrupt task file: {path}")
    return task


def load(path: str) -> Optional[Task]:
    try:
        with open(path, encoding="utf-8") as fh:
            return parse(fh.read(), path)
    except FileNotFoundError:
        return None


def update(path: str, fn: Callable[[Optional[Task]], Task]) -> None:
    def wrapper(text: Optional[str]) -> str:
        task = parse(text, path) if text is not None else None
        return json.dumps(fn(task), indent=2, sort_keys=True) + "\n"

    try:
        locked_update(path, wrapper)
    except TimeoutError:
        raise CkError(2, f"lock busy: {path}")
    except OSError as exc:
        raise CkError(2, f"cannot write {path}: {exc}")


def need(task: Optional[Task], slug: str) -> Task:
    if task is None:
        raise CkError(2, f"unknown slug: {slug} (run start first)")
    return task


def apply_step(task: Task, step_id: str, head: str, ts: int, note: str = "",
               next_: Optional[str] = None, begin: bool = False) -> Task:
    if task.get("planned_stop"):
        raise CkError(3, "planned stop is set: finish or roll back the current step, start none")
    if task.get("status") == "finished":
        raise CkError(3, "task is finished: no further steps")
    steps = task["steps"]
    same = [s for s in steps if s["id"] == step_id]  # repeated ids refresh in place
    entry = {"id": step_id, "status": "started" if begin else "done", "head": head,
             "ts": ts, "note": note}
    (same[-1].update(entry) if same else steps.append(entry))
    if next_ is not None:
        task["next"] = next_
    return task


def last_activity(task: Task) -> int:
    return max([int(s["ts"]) for s in task["steps"]] + [int(task.get("created", 0))])


def classify_stale(last: int, current: int, days: float) -> bool:
    return current - last > days * 86400


def pick_unfinished(tasks: List[Task], current: int, days: float,
                    limit: Optional[int] = None) -> List[str]:
    open_tasks = [t for t in tasks if t.get("status") == "open"]
    open_tasks.sort(key=last_activity, reverse=True)
    lines = []
    for task in open_tasks[:limit]:
        mark = " [stale]" if classify_stale(last_activity(task), current, days) else ""
        nxt = re.sub(r"\s+", " ", str(task.get("next") or "(not set)"))[:120]
        lines.append(f"{task['slug']}{mark} Resume at: {nxt}")
    return lines


def prereq_ok(spec: str, root: str) -> Optional[bool]:
    """True/False for a known spec, None for an unknown form. Never executes the spec."""
    kind, _, value = spec.partition(":")
    try:
        if kind == "disk" and value:
            gb = float(value)
            return shutil.disk_usage(root).free >= gb * 1024 ** 3 if 0 <= gb < math.inf else None
    except ValueError:
        return None
    return (shutil.which(value) is not None) if kind == "cmd" and value else None


def validate_workdir(raw: str) -> str:
    real = os.path.realpath(raw)
    if not os.path.isdir(real):
        raise CkError(5, f"work root is not an existing directory: {raw}")
    tmp = os.environ.get("TMPDIR")
    tmp_real = os.path.realpath(tmp) if tmp else None
    if tmp_real and tmp_real not in BAD_ROOTS and (real + os.sep).startswith(tmp_real + os.sep):
        print(f"warning: work root is under $TMPDIR: {real}", file=sys.stderr)
        return real
    for bad in BAD_ROOTS:
        if real == bad or real.startswith(bad + os.sep):
            raise CkError(5, f"work root must not be under {bad}: {real}")
    return real


def cmd_start(args: argparse.Namespace, root: str) -> int:
    path = task_path(root, args.slug)
    work = validate_workdir(args.workdir)
    for spec in args.prereq:
        if prereq_ok(spec, work) is None:
            raise CkError(2, f"unknown prereq spec: {spec!r} (use disk:<GB> or cmd:<name>)")

    def make(task: Optional[Task]) -> Task:
        if task is not None:
            raise CkError(2, f"task already started: {args.slug}")
        return {"schema": 1, "slug": args.slug, "created": now(), "work_root": work,
                "prereqs": list(args.prereq), "steps": [], "next": "", "planned_stop": False,
                "status": "open", "plan": args.plan or ""}

    os.makedirs(tasks_dir(root), exist_ok=True)
    update(path, make)
    print(f"started {args.slug}")
    return 0


def cmd_step(args: argparse.Namespace, root: str) -> int:
    path = task_path(root, args.slug)

    def fn(task: Optional[Task]) -> Task:
        task = need(task, args.slug)
        head = git_head(task["work_root"])
        if head is None:
            raise CkError(2, f"no git HEAD at work root: {task['work_root']}")
        return apply_step(task, args.step, head, now(), args.note or "", args.next, args.begin)

    update(path, fn)
    print(f"recorded {args.step}" + (" (started)" if args.begin else ""))
    return 0


def _set(slug: str, root: str, **fields: Any) -> int:
    def fn(task: Optional[Task]) -> Task:
        task = need(task, slug)
        task.update(fields)
        return task

    update(task_path(root, slug), fn)
    return 0


def cmd_resume(args: argparse.Namespace, root: str) -> int:
    task = need(load(task_path(root, args.slug)), args.slug)
    for spec in task["prereqs"]:
        if not prereq_ok(spec, task["work_root"]):
            print(f"prereq FAILED: {spec}")
            return 4
    print(f"Resume at: {task.get('next') or '(not set)'}")
    boot = _boot_epoch(now())
    if boot is not None and task["steps"]:
        if boot > max(int(s["ts"]) for s in task["steps"]):
            print("cause: host restarted since the last step")
        else:
            print("cause: no restart detected (process stop or host cap)")
    for step in task["steps"]:
        if step["status"] == "started":
            print(f"UNKNOWN OUTCOME {step['id']}: verify by hand, do not retry")
    if task.get("planned_stop"):
        _set(args.slug, root, planned_stop=False)
    return 0


def cmd_verify(args: argparse.Namespace, root: str) -> int:
    task = need(load(task_path(root, args.slug)), args.slug)
    head = git_head(task["work_root"])
    if head is None:
        raise CkError(2, f"no git HEAD at work root: {task['work_root']}")
    if any(s["status"] == "done" and s["head"] == head for s in task["steps"]):
        print(f"ok: checkpoint at HEAD {head[:12]}")
        return 0
    print(f"no checkpoint at HEAD {head[:12]}: record a step at this HEAD")
    return 7


def cmd_list(args: argparse.Namespace, root: str) -> int:
    base = tasks_dir(root)
    tasks: List[Task] = []
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        try:
            task = load(os.path.join(base, name)) if name.endswith(".json") else None
        except CkError:
            print(f"WARN skipped corrupt task file: {name}", file=sys.stderr)
            task = None
        if task is not None:
            tasks.append(task)
    days = float(os.environ.get("CK_RESUME_STALE_DAYS") or 7)
    for line in pick_unfinished(tasks, now(), days, args.max):
        print(line)
    return 0


HANDLERS: Dict[str, Callable[[argparse.Namespace, str], int]] = {
    "start": cmd_start, "step": cmd_step,
    "stop": lambda a, r: _set(a.slug, r, planned_stop=True),
    "done": lambda a, r: _set(a.slug, r, status="finished"), "resume": cmd_resume,
    "verify": cmd_verify, "list": cmd_list,
}


def _positive_int(value: str) -> int:
    if int(value) < 1:
        raise argparse.ArgumentTypeError("--max must be an integer >= 1")
    return int(value)


PARSER_SPEC: Dict[str, List[Tuple[Any, ...]]] = {
    "start": [("slug",), ("--workdir", {"required": True}),
              ("--prereq", {"action": "append", "default": []}), ("--plan",)],
    "step": [("slug",), ("step",), ("--note",), ("--next",),
             ("--begin", {"action": "store_true"})],
    "stop": [("slug",)], "done": [("slug",)], "resume": [("slug",)], "verify": [("slug",)],
    "list": [("--max", {"type": _positive_int})],
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="task-checkpoint.py", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name, specs in PARSER_SPEC.items():
        p = sub.add_parser(name)
        for spec in specs:
            p.add_argument(spec[0], **(spec[1] if len(spec) > 1 else {}))
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return HANDLERS[args.cmd](args, project_root())
    except CkError as exc:
        print(str(exc), file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
