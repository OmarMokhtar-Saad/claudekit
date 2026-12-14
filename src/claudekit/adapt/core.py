"""Marked-region primitives: constants, error type, find/render/apply region."""
from __future__ import annotations

import re
from typing import FrozenSet, List, Optional, Sequence, Tuple

#: Class 2 members that carry a receipt. Kept beside the ownership constants in
#: cli/main.py (PARTIAL_OWNED) and duplicated nowhere else.
#:
#: `local/CONSTITUTION.md` is the odd one: `ck adapt` writes into NEITHER a marked region
#: nor a key of it, so "partial" understates the kit's distance from it -- the installer
#: seeds it once and every line after that is the project's. It is listed here anyway
#: because this set is what the deletion paths consult: `cmd_uninstall` builds `removable`
#: from `unchanged`, and a preserved-but-never-edited CONSTITUTION.md hashes as `unchanged`
#: against the manifest written just after it was preserved. Without this entry the
#: installer would stop overwriting a project's constitution while `ck uninstall` went on
#: silently deleting it, under a prompt that never says the file was customized.
PARTIAL_OWNED_RELS = ("local/CLAUDE.project.md", "local/CONSTITUTION.md",
                      "hooks/config.json")

#: The region `ck adapt` owns inside .claude/local/CLAUDE.project.md.
REGION_ID = "PROJECT-ADAPT"
REGION_VERSION = 1

_MARKER_OPEN = "<!-- CLAUDEKIT:"
_START_SUFFIX = "START -->"
_END_SUFFIX = "END -->"
#: A fence OPENER: at most three leading spaces (four makes it literal text in
#: CommonMark, not a fence), then three or more backticks or tildes.
_FENCE_OPEN = re.compile(r"^(?P<indent> {0,3})(?P<fence>`{3,}|~{3,})(?P<info>.*)$")

#: The four keys adapt owns inside hooks/config.json's `project` subtree, and
#: nothing else. Mirrors install.sh's own setdefault-then-assign shape.
COMMAND_KEYS = ("build_cmd", "test_cmd", "lint_cmd", "coverage_cmd")


class AdaptError(Exception):
    """A refusal. The message names the file and the cause."""


# --------------------------------------------------------------------------- markers

class Region:
    """A parsed marked region: the line span it occupies and its declared version."""

    __slots__ = ("start", "end", "version")

    def __init__(self, start: int, end: int, version: Optional[int]):
        self.start, self.end, self.version = start, end, version


def _marker_id_and_version(line: str, suffix: str) -> Optional[Tuple[str, Optional[int]]]:
    """Tokenize one marker line, or None if it is not one.

    Line-STRUCTURED, not a regex over the user's prose. "Exact literal" cannot be
    taken literally because the version lives inside the marker, and a stale version
    has to be detectable before it is known. So: require the open and the suffix,
    then read an id and an OPTIONAL `vN` from between them.

    The version is optional on BOTH markers, symmetrically. Requiring it on START had
    a bug in it: a legacy region written without one would not be recognised as a
    region at all, and would collect a SECOND appended region on every run — the
    exact idempotence failure the concession exists to prevent.
    """
    stripped = line.strip()
    if not stripped.startswith(_MARKER_OPEN) or not stripped.endswith(suffix):
        return None
    inner = stripped[len(_MARKER_OPEN):-len(suffix)].strip()
    if not inner:
        return None
    parts = inner.split()
    ident = parts[0]
    version: Optional[int] = None
    if len(parts) == 2 and re.fullmatch(r"v\d+", parts[1]):
        version = int(parts[1][1:])
    elif len(parts) != 1:
        return None
    return ident, version


def fenced_lines(lines: Sequence[str]) -> FrozenSet[int]:
    """0-based indices of every line inside a CLOSED fenced code block.

    A bare ``in_fence = not in_fence`` toggle was wrong in two ways and both were
    measured through the CLI. One unmatched ``` desynchronises it for the rest of
    the file, so every marker below reads "fenced" — INCLUDING the region adapt
    itself had just written, so adapt appended a NEW region on every run
    (1 -> 2 -> 3 regions across three runs). And a four-space-indented ``` is
    literal text in CommonMark, yet a naive toggle flips on it too.

    So an opener needs at most three leading spaces, and its closer must use the
    SAME character, be at least as long, carry no info string, and also be indented
    at most three. An UNTERMINATED fence is NOT a fence: swallowing the rest of the
    file is precisely the failure above, so scanning resumes on the line after the
    false opener and a balanced pair further down is still recognised.
    """
    fenced: List[int] = []
    index, total = 0, len(lines)
    while index < total:
        opener = _FENCE_OPEN.match(lines[index].rstrip("\r\n"))
        if opener is None:
            index += 1
            continue
        fence = opener.group("fence")
        char, length = fence[0], len(fence)
        if char == "`" and "`" in opener.group("info"):
            # A backtick info string may not contain a backtick, so this is not an
            # opener at all — it is a longer run of backticks read wrongly.
            index += 1
            continue
        close = None
        for probe in range(index + 1, total):
            candidate = _FENCE_OPEN.match(lines[probe].rstrip("\r\n"))
            if (candidate is not None
                    and candidate.group("fence")[0] == char
                    and len(candidate.group("fence")) >= length
                    and not candidate.group("info").strip()):
                close = probe
                break
        if close is None:
            index += 1
            continue
        fenced.extend(range(index, close + 1))
        index = close + 1
    return frozenset(fenced)


def find_region(text: str, region_id: str = REGION_ID) -> Tuple[Optional[Region], List[int]]:
    """Locate `region_id`'s region. Returns (region_or_None, fenced_line_numbers).

    Raises AdaptError on a malformed shape — unterminated, an END before its START,
    or a second START — because a parser that does its best on a malformed region is
    how a user's prose gets eaten.

    Markers inside a fenced code block are SKIPPED, not refused. This repo's own docs
    quote these markers verbatim, and refusing on a fenced START carrying adapt's own
    id would brick the verb permanently for that project with no recovery path the
    user could discover. Their line numbers are returned so the report can say they
    were recognised and deliberately ignored.

    Every other `CLAUDEKIT:`-prefixed comment is ignored outright. All eleven
    `templates/*/CLAUDE.md` carry a different dialect
    (`<!-- CLAUDEKIT:PARALLEL-AGENTS-POLICY v1 -->` … `<!-- /CLAUDEKIT:… -->`) and
    those templates are what the installer renders into a target, so a parser that
    claimed every such comment would refuse on every fresh install.
    """
    region: Optional[Region] = None
    start_idx: Optional[int] = None
    start_version: Optional[int] = None
    fenced: List[int] = []
    lines = text.splitlines()
    inside = fenced_lines(lines)

    for idx, line in enumerate(lines):
        opened = _marker_id_and_version(line, _START_SUFFIX)
        closed = _marker_id_and_version(line, _END_SUFFIX)
        marker = opened if opened is not None else closed
        if marker is None:
            continue
        if marker[0] != region_id:
            continue
        if idx in inside:
            fenced.append(idx + 1)
            continue
        if opened is not None:
            if start_idx is not None:
                raise AdaptError(
                    f"region {region_id!r}: a second START at line {idx + 1} while the "
                    f"one at line {start_idx + 1} is still open")
            if region is not None:
                raise AdaptError(
                    f"region {region_id!r}: more than one region in the file "
                    f"(second START at line {idx + 1})")
            start_idx, start_version = idx, opened[1]
        else:
            if start_idx is None:
                raise AdaptError(
                    f"region {region_id!r}: END at line {idx + 1} with no START before it")
            region = Region(start_idx, idx, start_version if start_version is not None
                            else marker[1])
            start_idx, start_version = None, None

    if start_idx is not None:
        raise AdaptError(
            f"region {region_id!r}: START at line {start_idx + 1} is never closed")
    return region, fenced


def dominant_newline(text: str) -> str:
    """The file's prevailing line ending, so a CRLF file does not acquire mixed ones.

    A `\\r` before `-->` breaks a literal-anchor match, so a Windows checkout would
    collect a second appended region on every run. Tokenization strips it on read;
    this is the other half — the writer re-emits what the file already used.
    """
    crlf = text.count("\r\n")
    return "\r\n" if crlf and crlf >= (text.count("\n") - crlf) else "\n"


def render_region(body: str, region_id: str = REGION_ID,
                  version: int = REGION_VERSION) -> List[str]:
    """The marker block as lines. The writer always emits a version."""
    return ([f"{_MARKER_OPEN}{region_id} v{version} {_START_SUFFIX}"]
            + body.splitlines()
            + [f"{_MARKER_OPEN}{region_id} v{version} {_END_SUFFIX}"])


def apply_region(text: str, body: str, region_id: str = REGION_ID,
                 version: int = REGION_VERSION) -> Tuple[str, str, Optional[int]]:
    """Return (new_text, action, previous_version). Never rewrites outside the region.

    `action` is "replaced" or "appended". A file with no region gets one APPENDED —
    the bytes before it are preserved exactly, with no trailing-newline tidying,
    because those bytes are the user's.

    SPLICED, with ``keepends``, not decomposed and re-joined. The earlier revision
    did ``splitlines()`` then ``newline.join(...)``, which rewrote EVERY
    non-conforming line in a mixed-ending file — on the append path as well as the
    replace path — in a file whose stated contract is that outside the region is the
    user's and is never touched. Each untouched line now carries its own original
    terminator through verbatim; only the region's own slice is replaced.
    """
    region, _fenced = find_region(text, region_id)
    newline = dominant_newline(text)
    block = [line + newline for line in render_region(body, region_id, version)]
    lines = text.splitlines(keepends=True)

    if region is None:
        prefix = list(lines)
        if prefix:
            if not prefix[-1].endswith(("\n", "\r")):
                prefix[-1] = prefix[-1] + newline
            if prefix[-1].strip():
                prefix.append(newline)
        return "".join(prefix + block), "appended", None

    previous = region.version
    lines[region.start:region.end + 1] = block
    return "".join(lines), "replaced", previous
