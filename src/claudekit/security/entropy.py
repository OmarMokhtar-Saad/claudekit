"""Advisory entropy scan for secret-looking assignments in added lines.

Heuristic, advisory, never blocks, and never prints the matched value: a
"denylist speed bump, not a sandbox". A value is scored only when it is
assigned (``:`` or ``=``) to a name that contains a secret keyword; then its
Shannon entropy must reach ``MIN_ENTROPY_BITS``. The :class:`Finding` type has
no value field, so it cannot leak what it does not hold. A value containing a
gitleaks stopword (identifier words such as account or service) is treated as an
identifier, not a key.

Pure stdlib and self-contained: the vendored copy of ``security/`` must load
alone, so it cannot import ``claudekit.memory``. The ~6-line Shannon helper
(``shannon_entropy``) duplicates ``memory.shannon_bits_per_char`` on purpose.

Suppress a finding with ``ck-allow-entropy`` on the line, globs in
``.entropy-allow``, or path entries in ``.gitleaksignore`` (path level only).
"""

import base64
import binascii
import fnmatch
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import FrozenSet, List, Sequence, Tuple

from ._entropy_stopwords import STOPWORDS as _STOPWORDS

# Hybrid stopword match (gitleaks parity, measured): words of 4 characters or fewer
# (after stripping -_.) must equal a whole segment of the value, split on -_.;
# longer words match as substrings. Pure substring matching silenced up to 1.3
# percent of random keys. Applied only after the entropy gate.
_SHORT_STOPWORDS: FrozenSet[str] = frozenset(
    w.strip("-_.") for w in _STOPWORDS if len(w.strip("-_.")) <= 4
)
_LONG_STOPWORDS: Tuple[str, ...] = tuple(w for w in _STOPWORDS if len(w.strip("-_.")) > 4)
_SEGMENT_SPLIT = re.compile(r"[-_.]")

MIN_ENTROPY_BITS = 3.5
MIN_ENTROPY_LENGTH = 20
MAX_VALUE_LENGTH = 256  # longer is a blob (inline image), not a key
MAX_LINE_LENGTH = 2000  # longer lines are skipped so regex cost stays bounded
ALLOW_MARKER = "ck-allow-entropy"

# Bounded gaps keep this linear on adversarial input (unbounded runs around a
# keyword went quadratic, see plan-security-guard-hardening.md Step 1).
_ASSIGN = re.compile(
    r"([A-Za-z0-9_.-]{0,40}(?:api_?key|access_?key|secret_?key|auth_?token"
    r"|access_?token|api_?token|bearer_?token|client_?secret|private_?key"
    r"|secret|token|password|credential)[A-Za-z0-9_.-]{0,40})"
    r"[\"']?\s{0,8}[:=]\s{0,8}[\"']?([A-Za-z0-9._~+/=-]{20,})",
    re.IGNORECASE,
)
_HEX = re.compile(r"^[0-9a-fA-F]{32,}$")
_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_B64 = re.compile(r"^[A-Za-z0-9+/=]+$")
_PATH_PREFIXES = ("/", "./", "../", "http://", "https://", "file:", "s3:")
_PLACEHOLDERS = (
    "example", "changeme", "placeholder", "your_", "your-", "xxxx", "dummy", "redacted",
)
_SKIP_PATH = re.compile(
    r"(\.(lock|png|jpg|jpeg|gif|ico|woff2?|ttf|eot|pdf|svg)$"
    r"|(^|/)package-lock\.json$|\.min\.js$)"
)
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    name: str
    bits: float
    length: int


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    n = len(value)
    return -sum((c / n) * math.log2(c / n) for c in Counter(value).values())


def _is_base64_fixture(value: str) -> bool:
    if not _B64.match(value) or len(value) % 4:
        return False
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return False
    if not raw:
        return False
    printable = sum(1 for b in raw if 32 <= b < 127 or b in (9, 10, 13))
    return printable / len(raw) >= 0.9


def _is_benign(value: str) -> bool:
    if len(value) > MAX_VALUE_LENGTH:
        return True
    if _HEX.match(value) or _UUID.match(value):
        return True
    if not any(c.isdigit() for c in value) or not any(c.isalpha() for c in value):
        return True
    if value.lower().startswith(_PATH_PREFIXES):
        return True
    low = value.lower()
    if len(set(value)) == 1 or any(p in low for p in _PLACEHOLDERS):
        return True
    return _is_base64_fixture(value)


def _has_stopword(value: str) -> bool:
    """True when the value reads as an identifier (see the hybrid rule above)."""
    low = value.lower()
    if any(seg in _SHORT_STOPWORDS for seg in _SEGMENT_SPLIT.split(low)):
        return True
    return any(word in low for word in _LONG_STOPWORDS)


def _scan_line(line: str, path: str, lineno: int, min_bits: float) -> List[Finding]:
    if len(line) > MAX_LINE_LENGTH or ALLOW_MARKER in line:
        return []
    found: List[Finding] = []
    for m in _ASSIGN.finditer(line):
        value = m.group(2)
        if len(value) < MIN_ENTROPY_LENGTH or _is_benign(value):
            continue
        bits = shannon_entropy(value)
        if bits >= min_bits and not _has_stopword(value):
            found.append(Finding(path, lineno, m.group(1), bits, len(value)))
    return found


def scan_text(text: str, path: str, *, min_bits: float = MIN_ENTROPY_BITS) -> List[Finding]:
    out: List[Finding] = []
    for i, line in enumerate(text.split("\n"), start=1):
        out.extend(_scan_line(line, path, i, min_bits))
    return out


def scan_diff(diff_text: str, allow_paths: Sequence[str] = ()) -> List[Finding]:
    """Scan the added lines of a ``-U0`` unified diff."""
    out: List[Finding] = []
    path = ""
    skip = True
    in_hunk = False
    lineno = 0
    for raw in diff_text.split("\n"):
        if raw.startswith("diff --git "):
            in_hunk = False
            skip = True
            continue
        if not in_hunk and raw.startswith("+++ "):
            target = raw[4:].rstrip("\t")
            path = target[2:] if target.startswith("b/") else target
            skip = (
                target == "/dev/null"
                or bool(_SKIP_PATH.search(path))
                or any(fnmatch.fnmatch(path, pat) for pat in allow_paths)
            )
            continue
        m = _HUNK.match(raw)
        if m:
            in_hunk = True
            lineno = int(m.group(1))
            continue
        if not in_hunk:
            continue
        if raw.startswith("+"):
            if not skip:
                out.extend(_scan_line(raw[1:], path, lineno, MIN_ENTROPY_BITS))
            lineno += 1
    return out


def _read_lines(file: Path) -> List[str]:
    try:
        return file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def load_allow_paths(root: Path) -> List[str]:
    """Path globs from ``.gitleaksignore`` (``path:rule:line``) and ``.entropy-allow``."""
    paths: List[str] = []
    for entry in _read_lines(root / ".gitleaksignore"):
        entry = entry.strip()
        if entry and not entry.startswith("#"):
            paths.append(entry.split(":", 1)[0])
    for entry in _read_lines(root / ".entropy-allow"):
        entry = entry.strip()
        if entry and not entry.startswith("#"):
            paths.append(entry)
    return paths


def _clean(s: str) -> str:
    return re.sub(r"[^\x20-\x7e]", "?", s)


def format_finding(f: Finding) -> str:
    return (
        f"entropy-advisory: {_clean(f.path)}:{f.line} name={f.name} "
        f"bits={f.bits:.1f} len={f.length}"
    )
