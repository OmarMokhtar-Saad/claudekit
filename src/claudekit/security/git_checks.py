"""Git-specific checks: `git restore` worktree detection and credential-bearing remote URLs."""

import re
from typing import Iterator, Optional

# `git restore` needs its own check: worktree restore destroys uncommitted work,
# but pure `--staged` usage only unstages (worktree untouched) and stays allowed.
_GIT_WORD_RE = re.compile(r'\bgit\b')
_RESTORE_WORD_RE = re.compile(r'\brestore\b')
_SEGMENT_SPLIT_RE = re.compile(r'[;&|]')


def _iter_restore_args(command: str) -> Iterator[str]:
    """Yield, per segment where `git` is followed by `restore`, the text after the last `restore` word.

    Same match as the old `\\bgit\\b[^;&|]*\\brestore\\b([^;&|]*)`, but one pass per segment: the old
    pattern rescanned the rest of the segment at every `git`, quadratic on `git ` repeated. If the first
    `git` of a segment has no `restore` after it, no later `git` has either."""
    for segment in _SEGMENT_SPLIT_RE.split(command):
        git = _GIT_WORD_RE.search(segment)
        if not git:
            continue
        last: Optional["re.Match[str]"] = None
        for last in _RESTORE_WORD_RE.finditer(segment, git.end()):
            pass
        if last is not None:
            yield segment[last.end():]


def _git_restore_args(command: str) -> Optional[str]:
    """Args of the first git-restore segment, or None (kept for the command_validator re-export)."""
    return next(_iter_restore_args(command), None)


def _restore_args_violate(args: str) -> bool:
    # Safe only when --staged is present and no worktree flag pulls the
    # restore back into the working tree.
    return "--staged" not in args or "--worktree" in args or re.search(r'\s-[a-zA-Z]*W', args) is not None


def _git_restore_violation(command: str) -> bool:
    return any(_restore_args_violate(a) for a in _iter_restore_args(command))


# Git remote URLs with embedded credentials (`https://user:token@host`) land in .git/config,
# shell history and the process list. Text based and deliberately loose: a piece of the command
# (split on ; & | newline) is refused when it holds the word `git`, a remote-capable subcommand
# word and a credential URL. Quotes are not parsed. Each regex runs once per piece and the URL
# regexes start with the literal `://`, so the cost is linear. A secret in a variable or a bare
# user name with no known token prefix is not seen (speed bump, not a sandbox). The reason is
# a fixed string: nothing from the command is ever echoed. It lives in this module because it
# is a git-command check about command text, not file content. Nothing requires one file: the
# fail-open gates load the module with its siblings and the vendored copy ships the whole
# package (tests/test_validator_loaders.py).
_CRED_SEPARATORS = re.compile(r"[;&|\n]")
_CRED_CONTINUATION = re.compile(r"\\\r?\n")  # shell line continuation: backslash + newline
_CRED_GIT_WORD = re.compile(r"(?:^|[\s/('\"])git(?=\s)")
_CRED_SUBCOMMAND = re.compile(
    r"\s(?:remote|push|pull|fetch|clone|ls-remote|config|submodule)(?=\s|$)")
_CRED_USER_PASS = re.compile(r"://[^/\s:@'\"]+:[^/\s@'\"]+@")
_CRED_TOKEN_USER = re.compile(
    r"://(?:gh[oprsu]_|github_pat_|glpat-|xox[abprs]-|sk-|AKIA)[^/\s@'\"]*@")
_CRED_REASON = "git remote URL embeds credentials (use SSH or a credential helper)"


def _cred_piece_violates(piece: str) -> bool:
    if "://" not in piece:
        return False
    if not (_CRED_USER_PASS.search(piece) or _CRED_TOKEN_USER.search(piece)):
        return False
    return bool(_CRED_GIT_WORD.search(piece) and _CRED_SUBCOMMAND.search(piece))


def credential_url_violation(command: str) -> Optional[str]:
    """Return the fixed refusal reason when `command` embeds credentials in a git URL."""
    command = _CRED_CONTINUATION.sub("", command)
    for piece in _CRED_SEPARATORS.split(command):
        if _cred_piece_violates(piece):
            return _CRED_REASON
    return None
