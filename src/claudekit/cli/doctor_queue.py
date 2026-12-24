"""`ck doctor`: is the opt-in queue-events hook wired in a merge-queue repo?"""
import json
from pathlib import Path
from typing import Mapping, Optional, Sequence, Tuple

_SCRIPT_CMD = "python3 scripts/queue-register-hooks.py --hook events"
_UNWIRED = "queue-events hook not wired: /queue approve|drop|pause|resume are not recorded"


def _wires_events(path: Path) -> bool:
    """True when a UserPromptSubmit command in `path` runs queue-events.py."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    hooks = data.get("hooks") if isinstance(data, dict) else None
    groups = hooks.get("UserPromptSubmit") if isinstance(hooks, dict) else None
    for group in groups if isinstance(groups, list) else []:
        entries = group.get("hooks") if isinstance(group, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            command = entry.get("command") if isinstance(entry, dict) else None
            if isinstance(command, str) and "queue-events.py" in command:
                return True
    return False


def queue_events_check(project: Path, settings_files: Sequence[Path], repo: Optional[str],
                       trunk: Mapping[str, str], has_script: bool
                       ) -> Tuple[object, str, Optional[str]]:
    """(condition, detail, fix_cmd) for `ck doctor`; relative files are under `project`."""
    if repo not in trunk:
        return "skip", "not a queue repo", None
    if any(_wires_events(project / path) for path in settings_files):
        return True, "wired", None
    if has_script:
        return "warn", _UNWIRED, _SCRIPT_CMD
    return ("warn", _UNWIRED + "; wire it from a claudekit checkout "
            "(scripts/queue-register-hooks.py)", None)
