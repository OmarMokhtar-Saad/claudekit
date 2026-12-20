"""What the owner typed: parse a `/queue ...` prompt into a command and build the grant payload."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

PROMPT_CAP = 64
_PR_VERB = re.compile(r"/queue\s+(approve|drop)\s+#?([1-9][0-9]{0,8})")
_BARE_VERB = re.compile(r"/queue\s+(pause|resume)")


@dataclass(frozen=True)
class Command:
    verb: str
    pr: Optional[int] = None


def parse(prompt: object) -> Optional[Command]:
    """A Command only when the whole prompt is one exact `/queue` line; else None."""
    if not isinstance(prompt, str):
        return None
    text = prompt.strip()
    if "\n" in text or "\r" in text or len(text) > PROMPT_CAP:
        return None
    match = _PR_VERB.fullmatch(text)
    if match:
        return Command(match.group(1), int(match.group(2)))
    match = _BARE_VERB.fullmatch(text)
    return Command(match.group(1)) if match else None


def build_payload(cmd: Command, repo: str, session_id: str, work_id: Optional[str],
                  prompt: str) -> dict:
    payload: dict = {"verb": cmd.verb, "repo": repo}
    if cmd.pr is not None:
        payload["pr"] = cmd.pr
    payload["prompt_sha256"] = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    payload["session_id"] = session_id
    if work_id:
        payload["work_id"] = work_id
    return payload
