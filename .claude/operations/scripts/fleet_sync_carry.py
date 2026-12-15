"""fleet-sync carry helpers: B2 routing lines and B4 autoCompactWindow into a project."""
import contextlib
import json
import os
import re
from typing import List, Optional, Tuple

import atomic_io
from fleet_sync_config import CHECKLIST_LINE, GAP_LENS_LINES, ROUTING_ANCHOR

LOCK_TIMEOUT = 5.0


def _maybe_lock(path: str, dry: bool):
    """flock for a real write; a dry run takes no lock and writes nothing."""
    return contextlib.nullcontext() if dry else atomic_io.file_lock(path, LOCK_TIMEOUT)



# ---- B4: the auto-compact window ------------------------------------------------------
# The context cap that actually holds a session under 200K is a SETTING, `autoCompactWindow`
# in .claude/settings.json (the env var CLAUDE_CODE_AUTO_COMPACT_WINDOW would override the
# tester's /autocompact; the setting does not). install.sh copies settings.json; this script
# never touched it, so every install kitted before the setting existed was missed. The kit's
# own settings.json is the single producer of the value.
AUTOCOMPACT_KEY = "autoCompactWindow"
NOT_UTF8 = ("skipped", "settings.json: not valid UTF-8 -- left alone")


def read_autocompact_window(settings_path: str) -> Optional[int]:
    """The kit's `autoCompactWindow`, or None when the file or the key is missing."""
    try:
        with open(settings_path, encoding="utf-8") as fh:
            value = json.load(fh).get(AUTOCOMPACT_KEY)
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _routing_addition(body: str, stacks) -> str:
    addition = "" if "verification-gap-lens" in body else GAP_LENS_LINES
    for s in stacks:
        line = CHECKLIST_LINE.get(s)
        if line and f"{s}-review-checklist" not in body:
            addition += line
    return addition


def carry_routing_lines(path: str, stacks, dry: bool) -> Tuple[str, str]:
    """B2: insert missing routing lines after the anchor in code-reviewer.md.

    Returns (log_key, line). Reads with newline="" so a CRLF file stays CRLF: the
    inserted lines take the file's own line ending.
    """
    if not os.path.isfile(path):
        return "skipped", "code-reviewer.md: absent -- no routing edit"
    try:
        with _maybe_lock(path, dry):
            with open(path, encoding="utf-8", newline="") as fh:
                body = fh.read()
            count = body.count(ROUTING_ANCHOR)
            if count == 0:
                return "skipped", ("code-reviewer.md: routing anchor not found -- diverged "
                                   "beyond recognition, NOT forced")
            if count != 1:
                return "skipped", f"code-reviewer.md: anchor appears {count}x -- ambiguous, NOT forced"
            addition = _routing_addition(body, stacks)
            if not addition:
                return "skipped", "code-reviewer.md: routing already current"
            lines = addition.count("\n- ")
            if "\r\n" in body:
                addition = addition.replace("\n", "\r\n")
            if not dry:
                atomic_io.atomic_write_text(
                    path, body.replace(ROUTING_ANCHOR, ROUTING_ANCHOR + addition, 1))
            return "edited", f"code-reviewer.md: +{lines} routing line(s)"
    except TimeoutError:
        return "skipped", "code-reviewer.md: lock busy -- left alone"
    except UnicodeDecodeError:
        return "skipped", "code-reviewer.md: not valid UTF-8 -- left alone"
    except OSError as e:
        return "skipped", f"code-reviewer.md: not updated ({e.strerror or e}) -- left alone"


def carry_autocompact_window(project_dir: str, kit_value: int, dry: bool) -> Tuple[str, str]:
    """Insert `autoCompactWindow` into <project>/.claude/settings.json when the key is ABSENT.

    Returns (log_key, line) for the fleet report. Surgical: the key goes in as the first
    member, textually, so nothing else in the file is reformatted. Never overwrites: a present
    value, equal to the kit's or not, is the operator's and is logged as skipped.
    """
    path = os.path.join(project_dir, ".claude", "settings.json")
    if not os.path.isfile(path):
        return "skipped", f"settings.json: absent -- no {AUTOCOMPACT_KEY} edit"
    outcome: List[Tuple[str, str]] = []
    absent = ("skipped", f"settings.json: absent -- no {AUTOCOMPACT_KEY} edit")

    def compute(text: Optional[str]) -> Optional[str]:
        if text is None:  # the file vanished after the isfile check
            outcome.append(absent)
            return None
        try:
            settings = json.loads(text)
        except ValueError as e:
            outcome.append(("skipped", f"settings.json: not valid JSON ({e}) -- left alone"))
            return None
        if not isinstance(settings, dict):
            outcome.append(("skipped", "settings.json: top level is not an object -- left alone"))
            return None
        if AUTOCOMPACT_KEY in settings:
            current = settings[AUTOCOMPACT_KEY]
            if current == kit_value:
                outcome.append(("skipped",
                                f"settings.json: {AUTOCOMPACT_KEY}={kit_value} already present"))
                return None
            outcome.append(("skipped", (
                f"settings.json: {AUTOCOMPACT_KEY}={current!r} DIFFERS from the "
                f"kit's {kit_value} -- left alone (operator choice)")))
            return None
        if settings:
            brace = text.index("{")
            nl = "\r\n" if "\r\n" in text else "\n"
            m = re.match(r"\{[ \t]*\r?\n([ \t]*)", text[brace:])
            indent = m.group(1) if m else "  "
            new_text = (text[:brace + 1] + nl + indent + json.dumps(AUTOCOMPACT_KEY) + ": "
                        + str(kit_value) + "," + text[brace + 1:])
        else:
            nl = "\r\n" if "\r\n" in text else "\n"
            new_text = (json.dumps({AUTOCOMPACT_KEY: kit_value}, indent=2).replace("\n", nl)
                        + nl)
        merged = json.loads(new_text)  # the insertion must leave a valid file behind
        assert merged.get(AUTOCOMPACT_KEY) == kit_value
        outcome.append(("edited", f"settings.json: +{AUTOCOMPACT_KEY}={kit_value}"))
        return new_text

    if dry:
        try:
            with open(path, encoding="utf-8", newline="") as fh:
                compute(fh.read())
        except FileNotFoundError:
            return absent
        except UnicodeDecodeError:
            return NOT_UTF8
    else:
        try:
            atomic_io.locked_update(path, compute, timeout=LOCK_TIMEOUT)
        except TimeoutError:
            return "skipped", "settings.json: lock busy -- left alone"
        except UnicodeDecodeError:
            return NOT_UTF8
        except OSError as e:
            return "skipped", f"settings.json: not updated ({e.strerror or e}) -- left alone"
    return outcome[-1]
