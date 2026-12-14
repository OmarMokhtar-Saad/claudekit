"""Receipt ownership classes and the hooks/config.json command writer."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .core import COMMAND_KEYS, PARTIAL_OWNED_RELS, AdaptError

# ------------------------------------------------------------------------- ownership

class Ownership:
    """The receipt, split into the two classes, or the reason there is no split."""

    __slots__ = ("class1", "class2_receipted", "manifest")

    def __init__(self, class1: Sequence[str], class2_receipted: Sequence[str],
                 manifest: Dict[str, Any]):
        self.class1 = tuple(class1)
        self.class2_receipted = tuple(class2_receipted)
        self.manifest = manifest


def classify_ownership(manifest: Optional[Dict[str, Any]]) -> Ownership:
    """Split the receipt's `files` map into Class 1 and Class 2.

    Class 1 is the COMPLEMENT — every receipted key except the Class 2 members that
    carry a receipt. Stated as a complement because the receipt walk records
    everything under `.claude/` bar a small exclusion list, so any enumerated
    membership list drifts out of step with it the moment that walk changes.

    Manifest keys are relative to `.claude/`, so `.mcp.json` (project root) and the
    memory store are not in the key set at all and cannot be subtracted from it —
    Class 2 is two receipted members plus two unreceipted artifacts, not "three
    members".
    """
    if manifest is None:
        raise AdaptError(
            "no usable install receipt (.claudekit-manifest.json is absent or "
            "unparseable), so nothing here has known provenance")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise AdaptError(
            "the install receipt has no usable 'files' map, so nothing here has "
            "known provenance")
    partial = set(PARTIAL_OWNED_RELS)
    return Ownership(class1=sorted(set(files) - partial),
                     class2_receipted=sorted(set(files) & partial),
                     manifest=manifest)


def refuse_on_modified(modified: Sequence[str],
                       intended: Sequence[str]) -> Optional[str]:
    """The Class 1 pre-flight: a modified whole-file kit asset refuses the RUN.

    Not "skip that file". Mixed ownership means the tree's provenance is unknown, and
    a partial adapt over project-specific content is exactly what the fleet rule
    exists to prevent across the downstream repositories.
    """
    hit = sorted(set(modified) & set(intended))
    if not hit:
        return None
    return ("refusing: these kit-owned files differ from the install receipt, so "
            "this tree's provenance is unknown — " + ", ".join(hit))


# --------------------------------------------------------------- hooks/config.json

def apply_commands(text: str, commands: Dict[str, str]) -> Tuple[str, List[str]]:
    """Set adapt's four keys under `project`. Returns (new_text, keys_left_alone).

    The JSON analogue of a marked region, and the shape `install.sh` already uses:
    setdefault the subtree, assign the owned keys, re-emit everything else in value.
    Unknown keys are preserved rather than dropped, because they are the user's.
    Invalid JSON is a refusal, never a rewrite.

    A key adapt CANNOT evidence keeps whatever is already there. The earlier
    revision blanked it, and that was wrong twice over. `install.sh:495-497` writes
    all four keys EMPTY -- it never ships ClaudeKit's own `pytest`/`ruff` -- so on an
    adopted tree a non-empty value is the USER's, and blanking it destroyed their
    configuration on every run. Worse, `project-adaptation` Phase 2 explicitly tells
    the user to set the keys adapt could not derive, so the verb and the skill
    contradicted each other: the documented workflow was undone by the next run.
    Only an evidenced value overwrites; the rest are named in the report as kept.
    """
    try:
        config = json.loads(text) if text.strip() else {}
    except ValueError as exc:
        raise AdaptError(
            f"hooks/config.json is not valid JSON ({exc}); refusing to write") from exc
    if not isinstance(config, dict):
        raise AdaptError("hooks/config.json is not a JSON object; refusing to write")

    project = config.setdefault("project", {})
    if not isinstance(project, dict):
        raise AdaptError(
            "hooks/config.json 'project' is not an object; refusing to write")
    kept: List[str] = []
    for key in COMMAND_KEYS:
        value = commands.get(key)
        if value:
            project[key] = value
        elif project.get(key):
            kept.append(key)
        else:
            project[key] = ""
    return json.dumps(config, indent=2) + "\n", kept
