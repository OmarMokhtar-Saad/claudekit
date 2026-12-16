"""Quoted-heredoc handling: find `<<'EOF'` openers and blank their bodies, which bash
never expands, so literal text inside them is not mistaken for commands."""

import re
from typing import List, Tuple

# `<<'EOF'`, `<<"EOF"` and the tab-stripping `<<-'EOF'`. An UNQUOTED `<<EOF` is
# deliberately NOT matched: bash still expands that body, so `$(rm -rf /)` inside it is
# live code and has to stay visible to the validator.
_HEREDOC_OPEN_RE = re.compile(r"""<<(-?)[ \t]*(?:'([^']*)'|"([^"]*)")""")


def _quoted_heredoc_delimiters(line: str) -> List[Tuple[str, bool]]:
    """Delimiters of the QUOTED heredocs opened on one line, in the order bash reads them.

    Returns `(delimiter, strip_leading_tabs)` per opener. `<<<` is a here-string with no
    body at all and is stepped over: reading it as `<<` plus a quoted word would consume
    the following lines as a body that does not exist.

    Quote state is tracked within the line, so `echo "a <<'b'"` opens nothing. It is NOT
    carried between lines, and that is deliberate: when an earlier line leaves a quote
    open, this scanner reads the opener as live while the cross-line splitter reads the
    whole region as one quoted ARGUMENT - so the lines blanked here were already inert to
    the validator. The divergence can only remove text the splitter never segmented.
    """
    out: List[Tuple[str, bool]] = []
    in_single = in_double = in_comment = False
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and not in_single and not in_comment and i + 1 < n:
            i += 2
            continue
        if ch == "'" and not in_double and not in_comment:
            in_single = not in_single
        elif ch == '"' and not in_single and not in_comment:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            in_comment = True
        elif ch == "<" and not in_single and not in_double and not in_comment \
                and line.startswith("<<", i):
            if line.startswith("<<<", i):
                i += 3
                continue
            match = _HEREDOC_OPEN_RE.match(line, i)
            if match:
                delim = match.group(2) if match.group(2) is not None else match.group(3)
                out.append((delim, match.group(1) == "-"))
                i = match.end()
                continue
            i += 2
            continue
        i += 1
    return out


def _strip_quoted_heredoc_bodies(command: str) -> str:
    """Blank the bodies of QUOTED heredocs, preserving the line count.

    A quoted delimiter means bash performs no expansion whatsoever on the body: it is
    DATA handed to the command's stdin, not shell. Parsing it as shell produced real
    false refusals - `Malformed command (No closing quotation)` for any body containing
    an apostrophe, and a dangerous-pattern hit on prose that merely mentioned a
    blocklisted name.

    Only the per-line segmentation in validate() sees the stripped string. The
    whole-command DANGEROUS_PATTERNS scan still runs on the ORIGINAL, so
    `python3 <<'PY'` followed by `import subprocess` is still refused - interpreter
    smuggling is about what the body is FED TO, not about how the body parses.

    An unterminated heredoc returns the input untouched: the command is malformed, and
    the existing parser already fails it closed.
    """
    if "<<" not in command:
        return command
    lines = command.split("\n")
    out = list(lines)
    pending: List[Tuple[str, bool]] = []
    for i, line in enumerate(lines):
        if pending:
            delim, strip_tabs = pending[0]
            out[i] = ""
            candidate = line.lstrip("\t") if strip_tabs else line
            if candidate.rstrip("\r") == delim:
                pending.pop(0)
            continue
        pending = _quoted_heredoc_delimiters(line)
    if pending:
        return command
    return "\n".join(out)


def _quoted_heredoc_bodies(command: str) -> List[Tuple[str, str]]:
    """`(opener_line, body_text)` per QUOTED heredoc, in order, for the ask analyzer.

    Same loop shape as `_strip_quoted_heredoc_bodies`. An unterminated heredoc returns
    `[]`: the command is malformed and the existing parser already fails it closed.
    """
    if "<<" not in command:
        return []
    out: List[Tuple[str, str]] = []
    pending: List[Tuple[str, bool]] = []
    opener = ""
    body: List[str] = []
    for line in command.split("\n"):
        if pending:
            delim, strip_tabs = pending[0]
            candidate = line.lstrip("\t") if strip_tabs else line
            if candidate.rstrip("\r") == delim:
                pending.pop(0)
                out.append((opener, "\n".join(body)))
                body = []
            else:
                body.append(line)
            continue
        opener = line
        pending = _quoted_heredoc_delimiters(line)
    if pending:
        return []
    return out
