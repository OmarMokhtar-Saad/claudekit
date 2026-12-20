"""Air side of the mirror key: forced-command wrapper and authorized_keys line tooling.

The mirror key is ``command="ck queue mirror-serve --dir D",restrict``: the only thing it can run is one
``rsync --server --sender`` of the single state directory ``D``, which holds no token. There is no
``rrsync`` on macOS and ``restrict`` alone would be a full shell, so a ``command=`` is mandatory.
Everything here is pure or takes its dependencies as parameters.
"""
from __future__ import annotations

import os
import re
import shlex
from typing import Callable, List, Mapping, Optional

DENY_EXIT = 126
RSYNC_PATHS = ("/usr/bin/rsync", "/opt/homebrew/bin/rsync", "/usr/local/bin/rsync")
SERVE_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C"}
KEY_COMMENT = "ck-queue-mirror"
# Recorded from a real `rsync -a --delete` client (openrsync, rsync 2.6.9 compatible; see the test
# fixture): separate short options plus --delete-before and --dirs. rsync 3.x sends one
# -logDtpre.iLsfxCIvu cluster instead.
LONG_OPTS = frozenset((
    "--delete", "--delete-during", "--delete-before", "--delete-after", "--delete-delay",
    "--numeric-ids", "--dirs",
))
_TIMEOUT = re.compile(r"^--timeout=[0-9]{1,6}$")
_CLUSTER = re.compile(r"^-[A-Za-z0-9.]+$")
_BAD_BEFORE_E = frozenset("LkKHTBM")
_PUBKEY = re.compile(
    r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)|sk-ssh-ed25519@openssh\.com"
    r"|sk-ecdsa-sha2-nistp256@openssh\.com) [A-Za-z0-9+/=]{20,}(?: [^\s\"']{1,64})?$")
_CMD_VALUE = re.compile(r"^[A-Za-z0-9._/ -]+$")
_CMD_PREFIX = 'command="'


class Denied(Exception):
    """The ssh command is not the one allowed rsync invocation."""


def _opt_ok(tok: str) -> bool:
    if tok in LONG_OPTS or _TIMEOUT.match(tok):
        return True
    if tok.startswith("--") or not _CLUSTER.match(tok):
        return False
    before, sep, after = tok[1:].partition("e")
    if sep and not after.startswith("."):
        return False  # a bare -e takes a command argument (the remote shell)
    return not (set(before) & _BAD_BEFORE_E)


def _dir_ok(state_dir: str) -> bool:
    return (os.path.isabs(state_dir) and ".." not in state_dir.split("/")
            and state_dir == os.path.realpath(state_dir) and state_dir != "/")


def validate(original_command: Optional[str], state_dir: str) -> List[str]:
    """Return the rebuilt argv (argv[0] is ``rsync``) or raise ``Denied``."""
    if not original_command or not original_command.strip():
        raise Denied("no command")
    if not _dir_ok(state_dir):
        raise Denied("bad dir")
    try:
        toks = shlex.split(original_command)
    except ValueError:
        raise Denied("unparseable") from None
    if toks[:3] != ["rsync", "--server", "--sender"]:
        raise Denied("shape")
    rest = toks[3:]
    if len(rest) < 2 or rest[-2] != "." or rest[-1].rstrip("/") != state_dir:
        raise Denied("path")
    opts = rest[:-2]
    if not all(_opt_ok(t) for t in opts):
        raise Denied("option")
    return ["rsync", "--server", "--sender", *opts, ".", state_dir + "/"]


def find_rsync(exists: Callable[[str], bool]) -> Optional[str]:
    return next((p for p in RSYNC_PATHS if exists(p)), None)


def serve(env: Mapping[str, str], state_dir: str, exec_fn: Callable[[str, List[str], dict], int],
          stderr: Callable[[str], None], exists: Callable[[str], bool] = os.path.isfile) -> int:
    """Forced-command entry: exec the validated rsync, or deny with exit 126 (never a shell)."""
    cmd = env.get("SSH_ORIGINAL_COMMAND")
    try:
        argv = validate(cmd, state_dir)
    except Denied as exc:
        stderr("ck queue mirror-serve: denied (%s) %s" % (exc, repr((cmd or "")[:80])))
        return DENY_EXIT
    binary = find_rsync(exists)
    if binary is None:
        stderr("ck queue mirror-serve: rsync not found")
        return 127
    return exec_fn(binary, [binary, *argv[1:]], dict(SERVE_ENV))


# ---- authorized_keys line tooling -------------------------------------------------------------

def render_key_line(pubkey: str, ck_path: str, state_dir: str) -> str:
    """The one allowed mirror key line; raises ``ValueError`` for anything not a bare public key."""
    key = " ".join(pubkey.split())
    if not _PUBKEY.match(key):
        raise ValueError("not a bare public key (options or junk present)")
    for label, value in (("ck path", ck_path), ("state dir", state_dir)):
        if not os.path.isabs(value) or not _CMD_VALUE.match(value):
            raise ValueError("%s must be absolute and use only [A-Za-z0-9._/ -]" % label)
    parts = key.split(" ")
    return '%s%s queue mirror-serve --dir %s",restrict %s %s %s' % (
        _CMD_PREFIX, ck_path, state_dir, parts[0], parts[1], KEY_COMMENT)


def check_authorized_keys(text: str) -> List[int]:
    """1-based numbers of ``ck-queue-mirror`` lines that do not start with ``command="``."""
    bad = []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s and not s.startswith("#") and s.split()[-1] == KEY_COMMENT \
                and not s.startswith(_CMD_PREFIX):
            bad.append(n)
    return bad


def merge_line(existing: str, line: str) -> Optional[str]:
    """New file text with ``line`` appended, or None when it is already there (idempotent)."""
    if line in existing.splitlines():
        return None
    return existing + ("" if not existing or existing.endswith("\n") else "\n") + line + "\n"
