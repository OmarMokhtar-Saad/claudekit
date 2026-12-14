"""Quote-aware shell text parsing for the command validator: newline splitting, fd and
expansion stripping, command substitutions and per-command segmentation."""

import re
import shlex
from typing import List

from .command_rules import _REDIRECTS, _SEPARATORS

# Characters that can wrap or adjoin a command name without being part of it. An EMPTY
# expansion is removed by bash before the command is resolved, so `` `` ``, `$()`, `$''` and
# `$""` glued to a name were invisible to the shell and to the blocklist alike: ``rm -rf /`
# was ALLOW with safeMode off, and bash really did delete the file. A list of literal
# empty-expansion spellings is the same losing game as an env-name denylist - review added
# `$''` and `$""` to a set that started as backticks and `$()` - so this is a character class.
_EXPANSION_PUNCT = "`$()"


def _strip_adjacent_fds(command: str) -> str:
    """Remove file-descriptor numbers that are ADJACENT to a redirect, outside quotes.

    `2>/dev/null rm -rf /` segmented to base command `2`, so the blocklisted `rm` was never
    checked: ALLOW with safeMode off, confirmed against bash. Three constraints make removing
    the digit safe, and the first two were each a rejected design:

      * Adjacency. `2 > log` with a space runs a command NAMED `2` in bash. Dropping the digit
        there erased a real command name and let `2 > f; ls` through in the default mode.
      * Position, not value. Tracking "which digit strings appear adjacent somewhere" and then
        testing tokens by value let a quoted `'x 2>y'` elsewhere in the line poison the set and
        silently erase a genuine `2 > f` segment. Working on the raw string keeps each
        occurrence bound to its own position.
      * Quotes. `echo "a 2>b"` is an argument, not a redirect.

    Anything not matching all three is left exactly as it was, so a digit stays a base command
    whenever bash would treat it as one.
    """
    out: List[str] = []
    in_single = in_double = False
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if ch == "\\" and not in_single and i + 1 < n:
            out.append(ch)
            out.append(command[i + 1])
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif (ch.isdigit() and not in_single and not in_double
              and (not out or out[-1].isspace())):
            end = i
            while end < n and command[end].isdigit():
                end += 1
            if end < n and command[end] in "<>":
                i = end
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _expansion_stripped_base(parts: List[str]) -> str:
    """The base command with expansion punctuation removed - for DENY checks only.

    Never feed this to the allowlist. Measured on the first attempt at this fix, which used it
    everywhere: 5,118 REJECT -> ALLOW transitions over a 168,400-payload fuzz, because `$ls`
    and `` `ls` `` normalise to the allowlisted `ls`. A command substitution in command
    position is not `ls`; it is "run whatever this prints". Normalisation may only ever ADD
    rejections.
    """
    for tok in parts:
        stripped = "".join(ch for ch in tok if ch not in _EXPANSION_PUNCT)
        if stripped:
            return stripped.split("/")[-1].strip("\\")
    return ""


def _split_unquoted_newlines(command: str) -> List[str]:
    """Split a command on newlines that are OUTSIDE quotes and not backslash-escaped.

    Three shapes this must get right, each verified by a case in
    tests/test_validator_segmentation.py:

      * `ls\nrm -rf /`            -> two commands. A bare newline IS a separator, and
                                      missing that allowed a blocklisted `rm`.
      * `git commit -m "a\n\nb"`   -> ONE command. The newlines are inside an argument;
                                      splitting here rejects every trailer-bearing commit.
      * `ls \\\n -la`               -> ONE line, untouched. A backslash-escaped newline is a
                                      line continuation, and shlex already segments it the
                                      way it always has.

    An unterminated quote means the newline is treated as quoted, the line stays whole, and
    shlex then reports the quoting error - rejecting, which is the intended fail-closed
    outcome rather than an accident.

    A backslash inside a `#` comment does NOT escape the newline, and getting that wrong was
    a live fail-open: bash gives a backslash no special meaning in a comment, so
    `echo #<backslash><newline>rm -rf /` runs `rm` - while this splitter, applying
    line-continuation semantics unconditionally, swallowed the newline and handed shlex one
    line in which the comment glued itself to the next word, leaving `rm` out of command
    position. ALLOW in BOTH modes, measured. `in_comment` suppresses the escape for the rest
    of the line, and so do the quote characters: the comment body is INERT, exactly as bash
    treats it.

    Making only the escape inert was tried first and was itself a fail-open, caught by
    adversarial review: with `'` still toggling, `echo # don<backslash>'t<newline>rm -rf /`
    lost its escape pair, the apostrophe opened a quote, the newline read as quoted and the
    blocklisted `rm` was ALLOWED in both modes - 21 exploitable regressions over a 48k-payload
    differential fuzz. Escape state and quote state are not independent: suppressing one
    changes the parity of the other. A balanced quote in a comment (`echo #'<newline>rm -rf
    /<newline>#'`) hid a command the same way. Both are closed by making the whole comment
    body inert here. shlex still SEES the comment (commenters is disabled there), so an
    unbalanced quote in it is still reported as malformed and still fails closed.

    Two known over-approximations, unchanged by this round and stated so the next reader does
    not have to re-derive them: `#` starts a comment here at ANY unquoted position, including
    mid-word (`a#b`) and inside a heredoc body, where bash would not. Both can only cause MORE
    splitting or a malformed report, never less, so they err closed. And the differential fuzz
    behind this state machine covered `#`, quotes, backslashes and newlines only - NOT `;`,
    `|`, `&&`, `$()`, backticks, ANSI-C `$'...'` or heredocs. Zero regressions there is
    evidence about this alphabet, not a proof about the parser.
    """
    lines: List[str] = []
    buf: List[str] = []
    in_single = in_double = in_comment = False
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if ch == "\\" and not in_single and not in_comment and i + 1 < n:
            buf.append(ch)
            buf.append(command[i + 1])
            i += 2
            continue
        if ch == "'" and not in_double and not in_comment:
            in_single = not in_single
        elif ch == '"' and not in_single and not in_comment:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            in_comment = True
        elif ch == "\n" and not in_single and not in_double:
            lines.append("".join(buf))
            buf = []
            in_comment = False
            i += 1
            continue
        buf.append(ch)
        i += 1
    lines.append("".join(buf))
    return lines


def command_substitutions(command: str) -> List[str]:
    """Extract the payloads of `$(...)` and backtick substitutions."""
    subs = re.findall(r'\$\(([^()]*)\)', command)
    subs += re.findall(r'`([^`]*)`', command)
    return [s for s in subs if s.strip()]


def split_segments(command: str) -> List[List[str]]:
    """Tokenize and split into per-command segments on shell separators.

    Redirect operators and their targets are dropped so a redirect target
    is never mistaken for a command. Raises ValueError on unmatched quotes.

    `commenters` is disabled deliberately. shlex defaults to treating `#` as a
    comment and DISCARDING the rest of the line - which made it disagree with
    _split_unquoted_newlines() about where quotes are, and the disagreement was
    FAIL-OPEN. In `make test # don't rebuild\nrm -rf /` the splitter sees the
    apostrophe, treats the newline as quoted and passes the whole string through as
    one line; shlex then throws away `# don't rebuild`, never sees that apostrophe,
    finds no separator token, and reports a single segment with base `make` - so the
    blocklisted `rm` was ALLOWED, in both modes. Two parsers that must agree about
    quoting is the bug; disabling comment-stripping removes the disagreement at its
    source, and the same input now raises ValueError -> "Malformed command", which is
    the direction a security control must fail. A `#` inside quotes is unaffected.
    """
    lex = shlex.shlex(_strip_adjacent_fds(command), posix=True,
                      punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    tokens = list(lex)

    segments: List[List[str]] = []
    current: List[str] = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok in _REDIRECTS:
            skip_next = True
            continue
        if tok in _SEPARATORS or (tok and set(tok) <= {"&", "|", ";"}):
            if current:
                segments.append(current)
                current = []
            continue
        current.append(tok)
    if current:
        segments.append(current)
    return segments
