#!/usr/bin/env python3
"""Changelog files: one file per pull request under changelog.d/, merged into CHANGELOG.md at release.

    build-changelog.py --check      every entry in changelog.d/ is a well formed file
    build-changelog.py --release    move every file into CHANGELOG.md [Unreleased], then delete it
    build-changelog.py --released   fail while any file is left in changelog.d/ (used by release.yml)

Stdlib only. --root must be an existing directory (exit 2 otherwise). Exit 0 ok, 1 failure (ERROR lines on stderr), 2 usage error.
"""

import argparse
import os
import re
import shutil
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional, Sequence, Tuple

FOLDER = "changelog.d"
README = "README.md"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]*\.md")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
FENCE = "```"
UNRELEASED = "## [Unreleased]"
TEMP_NAME = ".CHANGELOG.md.tmp"


class Fragment(NamedTuple):
    name: str
    title: str
    body: List[str]


class ChangelogError(Exception):
    """CHANGELOG.md cannot take the merge; nothing was written."""


def _is_fence(line: str) -> bool:
    return line.strip().startswith(FENCE)


def _body_errors(body: List[str]) -> List[str]:
    """Problems in the lines after the title: only `- ` bullets and indented continuations."""
    errors: List[str] = []
    if not body:
        return ["no bullet after the title"]
    in_fence = False
    for index, line in enumerate(body):
        number = index + 2
        if line.startswith("- "):
            continue
        if line.strip() == "":
            if not in_fence:
                errors.append(f"line {number}: blank line inside the body")
        elif line.startswith("  ") and index > 0:
            if _is_fence(line):
                in_fence = not in_fence
        elif line.startswith("#"):
            errors.append(f"line {number}: extra heading")
        else:
            errors.append(f"line {number}: text must be a '- ' bullet or indented two spaces")
    if body[0].startswith("- ") is False:
        errors.append("the body must start with a '- ' bullet")
    if in_fence:
        errors.append("unbalanced code fence")
    return errors


def parse(name: str, raw: bytes) -> Tuple[Optional[Fragment], List[str]]:
    """Return (fragment, []) for a well formed file, else (None, errors)."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, ["not valid UTF-8"]
    text = text.replace("\r\n", "\n")
    if "\r" in text:
        return None, ["stray carriage return"]
    found = CONTROL_RE.search(text)
    if found:
        line_no = text.count("\n", 0, found.start()) + 1
        return None, [f"control character U+{ord(found.group()):04X} on line {line_no}"]
    lines = text.split("\n")
    while lines and lines[-1].strip() == "":
        lines.pop()
    if not lines:
        return None, ["file is empty"]
    if not lines[0].startswith("### "):
        return None, ["first line must be '### ' and a title"]
    title = lines[0][4:].strip()
    if not title:
        return None, ["empty title"]
    rest = lines[1:]
    while rest and rest[0].strip() == "":
        rest.pop(0)
    errors = _body_errors(rest)
    if errors:
        return None, errors
    return Fragment(name, title, rest), []


def load(folder: Path) -> Tuple[List[Fragment], List[str]]:
    """Read every entry of changelog.d/. README.md is skipped; anything else must be a fragment."""
    fragments: List[Fragment] = []
    errors: List[str] = []
    if not folder.exists():
        return fragments, errors
    if not folder.is_dir():
        return fragments, [f"{FOLDER} is not a folder"]
    for entry in sorted(folder.iterdir(), key=lambda p: p.name):
        if entry.name == README:
            continue
        if entry.is_symlink() or not entry.is_file() or not NAME_RE.fullmatch(entry.name):
            errors.append(f"{entry.name}: not a changelog file (name must match [a-z0-9][a-z0-9-]*.md)")
            continue
        try:
            fragment, problems = parse(entry.name, entry.read_bytes())
        except OSError as exc:
            fragment, problems = None, [str(exc)]
        errors.extend(f"{entry.name}: {p}" for p in problems)
        if fragment:
            fragments.append(fragment)
    return fragments, errors


def _unreleased(lines: List[str]) -> Tuple[int, int, List[Tuple[str, int, int]]]:
    """Return (heading index, end index, sections as (title, start, stop)) of [Unreleased]."""
    in_fence = False
    start = -1
    for i, line in enumerate(lines):
        if _is_fence(line):
            in_fence = not in_fence
        elif not in_fence and line.startswith(UNRELEASED):
            start = i
            break
    if start < 0:
        raise ChangelogError("CHANGELOG.md has no '## [Unreleased]' line")
    end, in_fence = len(lines), False
    heads: List[Tuple[str, int]] = []
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if _is_fence(line):
            in_fence = not in_fence
        elif not in_fence and line.startswith("## "):
            end = i
            break
        elif not in_fence and line.startswith("### "):
            heads.append((line[4:].strip(), i))
    else:
        if in_fence:
            raise ChangelogError("CHANGELOG.md has an unclosed code fence in [Unreleased]")
    stops = [h[1] for h in heads[1:]] + [end]
    return start, end, [(t, s, e) for (t, s), e in zip(heads, stops)]


def _last_content(lines: List[str], first: int, stop: int) -> int:
    """Index of the last non-blank line in lines[first:stop] (first itself when all blank)."""
    last = first
    for i in range(first, stop):
        if lines[i].strip():
            last = i
    return last


def _contains(lines: List[str], needle: List[str]) -> bool:
    size = len(needle)
    return any(lines[i:i + size] == needle for i in range(len(lines) - size + 1))


def _place(lines: List[str], frag: Fragment, msgs: List[Tuple[str, str]]) -> None:
    """Insert one fragment into [Unreleased] of `lines` (in place), or skip or warn."""
    start, end, sections = _unreleased(lines)
    same = [s for s in sections if s[0].casefold() == frag.title.casefold()]
    pool = [line for _, a, b in same for line in lines[a + 1:b]]
    if any(_contains(lines[a + 1:b], frag.body) for _, a, b in same):
        msgs.append(("out", f"SKIP {frag.name}: already in [Unreleased]"))
        return
    bullets = [line for line in frag.body if line.startswith("- ")]
    if any(line in pool for line in bullets):
        msgs.append(("err", f'WARNING {frag.name}: some lines already appear under '
                            f'"{frag.title}"; check for repeats'))
    if same:
        at = _last_content(lines, same[0][1], same[0][2]) + 1
        lines[at:at] = frag.body
    else:
        at = _last_content(lines, start, end) + 1
        lines[at:at] = ["", f"### {frag.title}"] + frag.body


def merge(text: str, fragments: Sequence[Fragment]) -> Tuple[str, List[Tuple[str, str]]]:
    """Return the new CHANGELOG text and the (stream, message) lines to print. Pure."""
    if "\r" in text:
        raise ChangelogError("CHANGELOG.md contains a carriage return")
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    _unreleased(lines)
    msgs: List[Tuple[str, str]] = []
    for frag in sorted(fragments, key=lambda f: f.name):
        _place(lines, frag, msgs)
    _, end, _ = _unreleased(lines)
    if end == len(lines):
        while lines and lines[-1] == "":
            lines.pop()
    elif lines[end - 1] != "":
        lines.insert(end, "")
    return "\n".join(lines) + "\n", msgs


def write_atomic(path: Path, text: str) -> None:
    """Write beside the target, then swap it in; the target is never half written."""
    tmp = path.with_name(TEMP_NAME)
    try:
        tmp.write_bytes(text.encode("utf-8"))
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _fail(errors: Sequence[str]) -> int:
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    return 1


def _released(folder: Path) -> int:
    left = sorted(p.name for p in folder.iterdir() if p.name != README) if folder.is_dir() else []
    if not left:
        print("OK: no changelog files left to release.")
        return 0
    errors = [f"{FOLDER}/{name} is not in CHANGELOG.md yet" for name in left]
    errors.append("run python3 scripts/build-changelog.py --release before tagging")
    return _fail(errors)


def _refuse_unsafe_target(target: Path) -> None:
    """Never replace a CHANGELOG.md that a swap of the directory entry would damage."""
    if target.is_symlink():
        raise ChangelogError("CHANGELOG.md is a symlink; refusing to replace it")
    if not target.exists():
        return
    info = target.stat()
    if not info.st_mode & 0o200:
        raise ChangelogError("CHANGELOG.md is read-only; refusing to replace it")
    if info.st_nlink > 1:
        raise ChangelogError("CHANGELOG.md has several hard links; refusing to replace it")


def _release(root: Path, fragments: List[Fragment]) -> int:
    if not fragments:
        print("Nothing to release.")
        return 0
    target = root / "CHANGELOG.md"
    try:
        _refuse_unsafe_target(target)
        new_text, msgs = merge(target.read_bytes().decode("utf-8", "strict"), fragments)
        write_atomic(target, new_text)
    except (ChangelogError, OSError, UnicodeDecodeError) as exc:
        return _fail([str(exc)])
    for stream, line in msgs:
        print(line, file=sys.stderr if stream == "err" else sys.stdout)
    failed = []
    for frag in fragments:
        try:
            (root / FOLDER / frag.name).unlink()
        except OSError as exc:
            failed.append(f"could not delete {FOLDER}/{frag.name}: {exc}")
    if failed:
        return _fail(failed)
    print(f"Released {len(fragments)} changelog files into CHANGELOG.md.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="build-changelog.py", description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ("check", "release", "released"):
        mode.add_argument(f"--{flag}", dest="mode", action="store_const", const=flag)
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        parser.error(f"--root {args.root} is not a directory")
    folder = args.root / FOLDER
    if args.mode == "released":
        return _released(folder)
    fragments, errors = load(folder)
    if errors:
        return _fail(errors)
    if args.mode == "check":
        print(f"OK: {len(fragments)} changelog files are well formed.")
        return 0
    return _release(args.root, fragments)


if __name__ == "__main__":
    sys.exit(main())
