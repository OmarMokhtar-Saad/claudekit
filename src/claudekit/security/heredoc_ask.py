"""Heredoc / here-string "ask, don't parse" analyzer: does a heredoc feed an interpreter?

Denylist speed bump, not a sandbox. This module asks, it does not parse the body: it never
reads a heredoc body as shell. Shells and `source`/`.` reading a heredoc or here-string
always ask; python/node/ruby/perl ask only when the body names a destructive call.

Known misses (not fixed here): `xargs bash`, `eval "$(cat <<'EOF'...)"`, unquoted
interpreter heredocs (`python3 <<PY`), interpreter here-strings, a shell named through a
variable (`$SHELL <<x`).
"""

import re
from typing import Optional

from .heredoc import _quoted_heredoc_bodies, _strip_quoted_heredoc_bodies

ASK_PREFIX = "Needs confirmation"

# Command position: start of text, after a separator, or right after `-c "` / `-c '`.
_CMDPOS = r"(?:^|[;&|(\n`]|-c\s+[\"'])\s*"
_PREFIX = r"(?:(?:env|command|exec|sudo|nohup|time)(?:\s+-\S+)*\s+)*(?:[A-Za-z_]\w*=\S*\s+)*"
_SHELL = r"(?:[^\s;&|<>]*/)?(?:bash|sh|zsh|dash|ksh)(?=[\s<]|$)"
_INTERP = r"(?:[^\s;&|<>]*/)?(?:python[0-9.]*|node|ruby|perl)(?=[\s<]|$)"
_SOURCE = r"(?:source|\.)(?=\s)"

_SHELL_HEREDOC_RE = re.compile(_CMDPOS + _PREFIX + _SHELL + r"[^;&|\n]*<<")
_SOURCE_HEREDOC_RE = re.compile(_CMDPOS + _PREFIX + _SOURCE + r"[^;&|\n]*<<")
_INTERP_HEREDOC_RE = re.compile(_CMDPOS + _PREFIX + _INTERP + r"[^;&|\n]*<<")
_QUOTED_DELIM_RE = re.compile(r"<<-?\s*(['\"])[^'\"\n]*\1")
_PIPE_RE = re.compile(r"(?<!\|)\|(?![|&])")
_CONSUMER_RE = re.compile(
    r"\s*" + _PREFIX + r"(?:(" + _SHELL + r"|" + _SOURCE + r")|(" + _INTERP + r"))")

# Token set of command_rules.py rows "python -c destructive body" and "node -e destructive
# body", plus ruby/perl spellings; tests assert parity with those rows.
DESTRUCTIVE_BODY_RE = re.compile(
    r"rmtree|os\.(?:remove|unlink|rmdir)|\.unlink\(|rmSync|rmdirSync|unlinkSync|fs\.rm\b"
    r"|FileUtils\.rm|File\.delete")


def _consumer(opener_line: str) -> Optional[str]:
    """Rule 3 verdict for one quoted heredoc: 'shell', 'interp' or None."""
    norm = _QUOTED_DELIM_RE.sub("<<D", opener_line)
    if "<<" not in norm:
        return None
    tail = norm[norm.index("<<"):]
    pipe = _PIPE_RE.search(tail)
    if not pipe:
        return None
    stage = re.split(r"[;&|]", tail[pipe.end():], maxsplit=1)[0]
    hit = _CONSUMER_RE.match(stage)
    if not hit:
        return None
    return "shell" if hit.group(1) else "interp"


def heredoc_ask_reason(command: str) -> Optional[str]:
    """Reason label when the command needs confirmation, else None."""
    if "<<" not in command:
        return None
    stripped = _strip_quoted_heredoc_bodies(command)
    if _SHELL_HEREDOC_RE.search(stripped):
        return "shell interpreter reads a heredoc"
    if _SOURCE_HEREDOC_RE.search(stripped):
        return "source/. reads stdin"
    for opener, body in _quoted_heredoc_bodies(command):
        consumer = _consumer(opener)
        if consumer == "shell":
            return "quoted heredoc piped into an interpreter"
        interp = consumer == "interp" or bool(_INTERP_HEREDOC_RE.search(opener))
        if interp and DESTRUCTIVE_BODY_RE.search(body):
            return "interpreter heredoc with a destructive body"
    return None
