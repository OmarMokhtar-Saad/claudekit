#!/usr/bin/env python3
"""failure-classify.py - classify failing build/test output: product, non-product, unknown.

Advisory, never blocking. A fix loop (build-error-resolver, /build-fix, autonomous-loop,
loop-operator, systematic-debugging) asks this BEFORE editing code to repair a red build:

  product      a code defect (assertion, type error, syntax error): the fix loop proceeds
  non_product  the environment (missing binary, network, permission, port in use, timeout,
               resource, toolchain, flake): no code edit, report or escalate
  unknown      cannot tell (for example a missing module): diagnose first

Usage:  failure-classify.py [--file PATH] [--status N] [--exit-code]   (stdin when no --file)
Prints one JSON object. Exit 0 on any verdict; with --exit-code a non_product verdict exits 3;
exit 2 on usage or IO error. A product hit always wins over a non-product hit: a wasted fix
iteration is cheaper than a real bug hidden behind a noisy log line (callers' iteration caps
bound it). Residual: `KeyError: 'HOME'` from a bad env var can still read as product. Callers treat a crash as `unknown` (fail open to today's behavior).

Python 3.9, stdlib only, no state. Prompt-enforced: nothing blocks an edit after a verdict.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outcome_parsers import strip_ansi  # noqa: E402

MAX_BYTES = 200 * 1024
MAX_LINE = 2000
EVIDENCE_MAX = 160
EVIDENCE_LINES = 5

# (category, confidence, regex) - tight literal tokens only, no nested quantifiers.
NON_PRODUCT: List[Tuple[str, str, "re.Pattern[str]"]] = [
    (cat, conf, re.compile(rx, re.I if ci else 0))
    for cat, conf, ci, rx in [
        ("missing_binary", "high", False, r"command not found"),
        ("missing_binary", "high", False, r"spawn \S+ ENOENT"),
        ("missing_binary", "high", False, r"executable file not found in \$PATH"),
        ("missing_binary", "high", False, r"is not recognized as an internal or external command"),
        ("missing_binary", "high", False, r"linker .{1,40} not found"),
        ("network", "high", False, r"ECONNREFUSED|ECONNRESET|ENOTFOUND|EAI_AGAIN"),
        ("network", "high", True, r"Temporary failure in name resolution|Could not resolve host"),
        ("network", "high", True, r"Network is unreachable|Connection refused"),
        ("network", "high", True, r"Failed to establish a new connection"),
        ("network", "high", False, r"CERTIFICATE_VERIFY_FAILED|npm ERR! network"),
        ("permission", "high", False, r"EACCES|EPERM|PermissionError"),
        ("permission", "high", True, r"Permission denied|Operation not permitted"),
        ("port_in_use", "high", False, r"EADDRINUSE"),
        ("port_in_use", "high", True, r"Address already in use"),
        ("timeout", "low", False, r"ETIMEDOUT|Command timed out|TimeoutExpired"),
        ("timeout", "low", False, r"Timeout of \d+ms exceeded"),
        ("resource", "high", False, r"ENOSPC|EMFILE|No space left on device"),
        ("resource", "high", True, r"Too many open files|heap out of memory"),
        ("resource", "high", True, r"Cannot allocate memory"),
        ("toolchain", "high", False, r"The engine \".+\" is incompatible"),
        ("toolchain", "high", False, r"Cannot connect to the Docker daemon"),
        ("toolchain", "high", False, r"xcode-select: error"),
        ("toolchain", "high", False, r"index\.lock"),
        ("toolchain", "high", True, r"rate limit"),
        ("flake", "low", False, r"\bRERUN\b"),
        ("flake", "low", True, r"passed on retry|(?<![\w./@-])flaky(?![\w/-])(?!\.\w)"),
    ]
]

PRODUCT: List["re.Pattern[str]"] = [
    re.compile(rx)
    for rx in [
        r"AssertionError",
        r"^E\s+assert\b",
        r"^\s*(Expected|Received):",
        r"\bTS\d{4}\b",
        r"error\[E\d{4}\]",
        r"\bundefined: ",
        r"imported and not used",
        r"SyntaxError|NameError|TypeError|AttributeError|ReferenceError",
        r": error: .{1,200}\[[a-z][a-z-]*\]\s*$",
        r"^\S+:\d+:\d+: [A-Z]{1,4}\d{2,4}\b",
        r"\b(?:ValueError|KeyError|IndexError|ZeroDivisionError|RecursionError|UnboundLocalError)\b",
        r"\b(?:AssertionFailedError|NullPointerException)\b",
        r"^\s*panic: runtime error: (?:index out of range|slice bounds out of range|"
        r"invalid memory address or nil pointer dereference|integer divide by zero)",
        r"^\s*\S+\.go:\d+: .*\bgot\b.*\bwant\b",
        r"assertion `left (?:==|!=) right` failed|assertion failed:",
        r"index out of bounds: the len is \d+ but the index is \d+",
    ]
]

# Ambiguous: project code (product) or a missing third-party package (environment).
IMPORT = re.compile(r"ModuleNotFoundError|ImportError|Cannot find module")
OTHER_UNKNOWN = re.compile(r"make: \*\*\* .*Error|\bFAILED\b")

STATUS_HINTS = {
    127: ("missing_binary", "high"),
    126: ("permission", "high"),
    124: ("timeout", "low"),
    137: ("resource", "low"),
}
RERUN_CATEGORIES = ("timeout", "flake")


def _evidence(line: str) -> str:
    return line.strip()[:EVIDENCE_MAX]


def _scan(text: str) -> Tuple[List[str], List[Tuple[str, str, str]], bool]:
    """Return (product evidence, [(category, confidence, line)], import_seen)."""
    product: List[str] = []
    non_product: List[Tuple[str, str, str]] = []
    import_seen = False
    for raw in strip_ansi(text).splitlines():
        line = raw[:MAX_LINE]
        if any(rx.search(line) for rx in PRODUCT):
            product.append(_evidence(line))
        for cat, conf, rx in NON_PRODUCT:
            if rx.search(line):
                non_product.append((cat, conf, _evidence(line)))
                break
        if IMPORT.search(line):
            import_seen = True
    return product, non_product, import_seen


def _verdict(cls: str, category: str, action: str, conf: str,
             evidence: Sequence[str], also: Sequence[str]) -> Dict[str, Any]:
    return {"class": cls, "category": category, "action": action, "confidence": conf,
            "evidence": list(evidence)[:EVIDENCE_LINES], "also_non_product": list(also)}


def _distinct(cats: Sequence[str], skip: Optional[str] = None) -> List[str]:
    seen: List[str] = []
    for cat in cats:
        if cat != skip and cat not in seen:
            seen.append(cat)
    return seen


def classify(text: str, status: Optional[int] = None) -> Dict[str, Any]:
    """Pure function: output text (+ optional exit status) -> verdict dict."""
    product, non_product, import_seen = _scan(text)
    cats = [c for c, _, _ in non_product]
    if product:
        return _verdict("product", "code_defect", "fix", "high", product, _distinct(cats))
    if non_product:
        cat, conf, _ = non_product[0]
        action = "rerun-once" if cat in RERUN_CATEGORIES else "escalate"
        return _verdict("non_product", cat, action, conf, [e for _, _, e in non_product],
                        _distinct(cats, skip=cat))
    if import_seen:
        ev = [_evidence(ln[:MAX_LINE]) for ln in text.splitlines() if IMPORT.search(ln)]
        return _verdict("unknown", "import", "diagnose", "low", ev, [])
    if status in STATUS_HINTS:
        cat, conf = STATUS_HINTS[status]
        action = "rerun-once" if cat in RERUN_CATEGORIES else "escalate"
        return _verdict("non_product", cat, action, conf, ["exit status %d" % status], [])
    ev = [_evidence(ln[:MAX_LINE]) for ln in text.splitlines() if OTHER_UNKNOWN.search(ln)]
    return _verdict("unknown", "other", "diagnose", "low", ev, [])


def _tail(stream: Any) -> bytes:
    """Last MAX_BYTES of a stream read in chunks (peak memory stays bounded)."""
    buf = b""
    while True:
        chunk = stream.read(65536)
        if not chunk:
            return buf
        buf = (buf + chunk)[-MAX_BYTES:]


def _read(path: Optional[str]) -> str:
    if path:
        with open(path, "rb") as fh:
            try:
                size = fh.seek(0, os.SEEK_END)
                fh.seek(max(0, size - MAX_BYTES))
                data = fh.read(MAX_BYTES)
            except OSError:  # not seekable (FIFO, pipe): read it in chunks
                data = _tail(fh)
    else:
        data = _tail(sys.stdin.buffer)
    return data[-MAX_BYTES:].decode("utf-8", errors="replace")


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Classify failing build/test output.")
    ap.add_argument("--file", help="read output from PATH (default: stdin)")
    ap.add_argument("--status", type=int, help="exit status of the failing command")
    ap.add_argument("--exit-code", action="store_true", help="exit 3 on a non_product verdict")
    args = ap.parse_args(argv)
    try:
        text = _read(args.file)
    except OSError as exc:
        print("failure-classify: cannot read input: %s" % exc, file=sys.stderr)
        return 2
    verdict = classify(text, args.status)
    print(json.dumps(verdict))
    return 3 if args.exit_code and verdict["class"] == "non_product" else 0


if __name__ == "__main__":
    sys.exit(main())
