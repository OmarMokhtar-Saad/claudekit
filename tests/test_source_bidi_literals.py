"""Bandit B613: no literal bidi or zero-width code point in scanned sources (ASCII-only spelling)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".claude" / "operations" / "scripts"
BIDI = {0x061C, 0x200E, 0x200F} | set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A))
ZERO_WIDTH = {0x200B, 0x200C, 0x200D}
OLD = [(0x00, 0x1F), (0x7F, 0x9F), (0x60, 0x60), (0x200B, 0x200F),
       (0x202A, 0x202E), (0x2066, 0x2069)]


def _offenders(points):
    chars = [chr(cp) for cp in points]
    files = list(SCRIPTS.rglob("*.py")) + list((ROOT / "src").rglob("*.py"))
    return [str(f) for f in files
            if any(c in f.read_text(encoding="utf-8", errors="replace") for c in chars)]


def _load():
    spec = importlib.util.spec_from_file_location("pme_under_test", SCRIPTS / "project_map_extract.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_no_literal_bidi_codepoint_in_bandit_scanned_sources():
    assert _offenders(BIDI) == []
    assert _offenders(ZERO_WIDTH) == []


def test_bad_chars_class_matches_exactly_the_old_set():
    mod = _load()
    for cp in range(0, 0x110000):
        want = any(lo <= cp <= hi for lo, hi in OLD)
        assert bool(mod._BAD_CHARS.match(chr(cp))) == want, hex(cp)


def test_sanitize_still_strips_bidi_and_zero_width():
    mod = _load()
    text = "a" + chr(0x200B) + "b" + chr(0x202E) + "c" + chr(0x2066) + "d"
    assert mod.sanitize(text, 80) == "a b c d"
