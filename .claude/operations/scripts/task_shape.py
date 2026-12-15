"""Shape check for a parsed task file: the types the task-checkpoint consumers index into."""
from typing import Any, Dict, Tuple

# field -> (type, required)
TASK_FIELDS: Dict[str, Tuple[type, bool]] = {
    "slug": (str, True), "work_root": (str, True), "status": (str, True),
    "created": (int, False), "next": (str, False),
}
STEP_FIELDS: Dict[str, type] = {"id": str, "status": str, "head": str, "ts": int}
STEP_STATUSES = ("started", "done")


def _typed(value: Any, kind: type) -> bool:
    return isinstance(value, kind) and not (kind is int and isinstance(value, bool))


def _step_ok(step: Any) -> bool:
    return (isinstance(step, dict)
            and all(k in step and _typed(step[k], t) for k, t in STEP_FIELDS.items())
            and step["status"] in STEP_STATUSES)


def shape_ok(task: Dict[str, Any]) -> bool:
    """True when every field the consumers read has the expected type."""
    for name, (kind, required) in TASK_FIELDS.items():
        if name in task and not _typed(task[name], kind):
            return False
        if required and name not in task:
            return False
    prereqs, steps = task.get("prereqs"), task.get("steps")
    return (isinstance(prereqs, list) and all(isinstance(p, str) for p in prereqs)
            and isinstance(steps, list) and all(_step_ok(s) for s in steps))
