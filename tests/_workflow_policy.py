"""Text-level policy checks for the CI workflow files (stdlib only, no YAML parser).

`violations(name, text)` returns one string per broken rule, each starting with a
check id (`perm`, `pin`, `trigger`, `timeout`, `persist`, `bandit`, `pipaudit`), so the
same function runs on the real file and on a mutated copy of it."""
import re
from pathlib import Path
from typing import Dict, List, Optional

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
EXPECTED_IGNORES = {"PYSEC-2026-1845", "PYSEC-2026-3447", "GHSA-xmj3-9gf7-h52w"}
MAX_TIMEOUT = 60


def jobs(text: str) -> Dict[str, str]:
    """Job name -> job body, from the `jobs:` mapping (2-space job keys)."""
    head, sep, tail = text.partition("\njobs:\n")
    if not sep:
        return {}
    parts = re.split(r"^  (\S[^\n]*):\n", tail, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def _perm(text: str) -> List[str]:
    out = []
    top = re.search(r"^permissions:\n((?:  .*\n)+)", text, re.M)
    if top is None or [s.strip() for s in top.group(1).splitlines()] != ["contents: read"]:
        out.append("perm: top-level permissions must be exactly `contents: read`")
    for name, body in jobs(text).items():
        block = re.search(r"^    permissions:\n((?:      .*\n)+)", body, re.M)
        if block and any(not s.strip().endswith(": read") for s in block.group(1).splitlines()):
            out.append("perm: job %s has a non-read permission" % name)
    if re.search(r":\s*write\b|write-all", text):
        out.append("perm: a write permission is granted")
    return out


def _pin(text: str) -> List[str]:
    out = []
    for m in re.finditer(r"^\s*(?:- )?uses:\s*(\S+)", text, re.M):
        ref = m.group(1)
        if not ref.startswith("./") and not re.search(r"@[0-9a-f]{40}$", ref):
            out.append("pin: %s is not pinned to a 40-hex SHA" % ref)
    return out


def _trigger(text: str) -> List[str]:
    on = re.search(r"^on:\n((?:(?:  .*)?\n)+)", text, re.M)
    block = on.group(1) if on else ""
    out = []
    for event in ("pull_request", "push"):
        if not re.search(r"^  %s:\n    branches: \[main\]$" % event, block, re.M):
            out.append("trigger: %s must run on branches [main] only" % event)
    cron = re.search(r"^  schedule:\n    - cron: '([^']+)'$", block, re.M)
    if cron is None or len(cron.group(1).split()) != 5:
        out.append("trigger: a schedule with one 5-field cron is required")
    return out


def _timeout(text: str) -> List[str]:
    out = []
    for name, body in jobs(text).items():
        m = re.search(r"^    timeout-minutes:\s*(\d+)\s*$", body, re.M)
        if m is None or not 1 <= int(m.group(1)) <= MAX_TIMEOUT:
            out.append("timeout: job %s needs timeout-minutes 1..%d" % (name, MAX_TIMEOUT))
    return out


def _persist(text: str) -> List[str]:
    out = []
    for m in re.finditer(r"uses: actions/checkout@\S+[^\n]*\n((?:(?!      - ).*\n)*)", text):
        if "persist-credentials: false" not in m.group(1):
            out.append("persist: an actions/checkout step lacks persist-credentials: false")
    return out


def _bandit(text: str, root: Path) -> List[str]:
    m = re.search(r"^\s*bandit -r (.+)$", text, re.M)
    if m is None:
        return ["bandit: no bandit command found"]
    tokens = m.group(1).split()
    out = []
    if "-ll" not in tokens:
        out.append("bandit: -ll (MEDIUM and above) is missing")
    paths = []
    for tok in tokens:
        if tok.startswith("-"):
            break
        paths.append(tok)
    for p in paths or [""]:
        if not p or not (root / p).is_dir():
            out.append("bandit: scan path %r is not a directory in the repo" % p)
    return out


def _pipaudit(text: str, root: Path) -> List[str]:
    m = re.search(r"^\s*pip-audit\b.*?(?:\n\n|\Z)", text, re.M | re.S)
    if m is None:
        return ["pipaudit: no pip-audit command found"]
    cmd = " ".join(m.group(0).split())
    out = []
    if "-r tests/requirements.txt" not in cmd or not (root / "tests/requirements.txt").is_file():
        out.append("pipaudit: must audit -r tests/requirements.txt (file must exist)")
    ids = set(re.findall(r"--ignore-vuln\s+(\S+)", cmd))
    if ids != EXPECTED_IGNORES:
        out.append("pipaudit: ignore set %s != %s; a deliberate change edits "
                   "EXPECTED_IGNORES in the same PR" % (sorted(ids), sorted(EXPECTED_IGNORES)))
    return out


def violations(name: str, text: str, root: Optional[Path] = None) -> List[str]:
    base = root or REPO
    found = _perm(text) + _pin(text) + _trigger(text) + _timeout(text) + _persist(text)
    if name == "security.yml":
        found += _bandit(text, base) + _pipaudit(text, base)
    return found
