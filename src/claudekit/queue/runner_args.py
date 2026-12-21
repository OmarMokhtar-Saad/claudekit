"""The one trust boundary of the Pro runner: parse ``SSH_ORIGINAL_COMMAND`` or refuse it.

Closed grammar, ASCII only, ``re.fullmatch`` everywhere (never ``$``), no shell, no echo.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

MAX_RAW = 4096
MAX_TESTS = 50
MAX_TEST_LEN = 200

_BATCH = re.compile(r"b-[0-9]{8}-[0-9a-f]{6}", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{40}", re.ASCII)
_NONCE = re.compile(r"[0-9a-f]{32}", re.ASCII)
_PATH = re.compile(r"tests/[A-Za-z0-9_/.-]+\.py", re.ASCII)
_CHECK = re.compile(r"checks:[a-z][a-z0-9-]{0,39}", re.ASCII)
_SEGMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_\[\].,=+-]*", re.ASCII)
# verb -> (fixed field count after the verb, takes test ids)
_VERBS: Dict[str, Tuple[int, bool]] = {
    "start": (3, False),
    "status": (1, False),
    "failing": (3, True),
    "cancel": (1, False),
}


class ArgError(Exception):
    """Refused input; ``reason`` is a fixed code, never a piece of the input."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Command:
    verb: str
    batch_id: str
    sha: Optional[str] = None
    nonce: Optional[str] = None
    tests: Tuple[str, ...] = ()


def is_sha(s: object) -> bool:
    return isinstance(s, str) and _SHA.fullmatch(s) is not None


def is_batch_id(s: object) -> bool:
    return isinstance(s, str) and _BATCH.fullmatch(s) is not None


def is_nonce(s: object) -> bool:
    return isinstance(s, str) and _NONCE.fullmatch(s) is not None


def is_check_id(s: object) -> bool:
    return isinstance(s, str) and _CHECK.fullmatch(s) is not None


def is_test_id(s: object) -> bool:
    if is_check_id(s):
        return True
    if not isinstance(s, str) or not 0 < len(s) <= MAX_TEST_LEN:
        return False
    path, *segments = s.split("::")
    if _PATH.fullmatch(path) is None:
        return False
    if any(part in ("", ".", "..") for part in path.split("/")):
        return False
    return all(_SEGMENT.fullmatch(seg) is not None for seg in segments)


def _printable_ascii(raw: str) -> bool:
    return all(0x20 <= ord(ch) <= 0x7E for ch in raw)


def _tokens(raw: Optional[str]) -> List[str]:
    if not raw:
        raise ArgError("empty")
    if len(raw) > MAX_RAW:
        raise ArgError("too_long")
    if not _printable_ascii(raw):
        raise ArgError("bad_chars")
    tokens = raw.split(" ")
    if any(tok == "" for tok in tokens):
        raise ArgError("bad_spacing")
    return tokens


def _arity(verb: str, rest: List[str]) -> None:
    fixed, takes_ids = _VERBS[verb]
    if takes_ids:
        if len(rest) < fixed:
            raise ArgError("bad_arity")
    elif len(rest) != fixed:
        raise ArgError("bad_arity")


def _tests(ids: List[str]) -> Tuple[str, ...]:
    if not ids:
        raise ArgError("bad_test_id")
    unique = tuple(dict.fromkeys(ids))
    if len(unique) > MAX_TESTS:
        raise ArgError("too_many_tests")
    if not all(is_test_id(t) for t in unique):
        raise ArgError("bad_test_id")
    return unique


def parse(raw: Optional[str]) -> Command:
    """Return the Command or raise ``ArgError``. Every step fails closed."""
    tokens = _tokens(raw)
    verb, rest = tokens[0], tokens[1:]
    if verb not in _VERBS:
        raise ArgError("bad_verb")
    _arity(verb, rest)
    if not is_batch_id(rest[0]):
        raise ArgError("bad_batch_id")
    if verb in ("status", "cancel"):
        return Command(verb, rest[0])
    if not is_sha(rest[1]):
        raise ArgError("bad_sha")
    if not is_nonce(rest[2]):
        raise ArgError("bad_nonce")
    tests = _tests(rest[3:]) if verb == "failing" else ()
    return Command(verb, rest[0], rest[1], rest[2], tests)
