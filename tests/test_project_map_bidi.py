"""bandit B613 (HIGH) flags raw bidi characters in source: the sanitizer spells them as escapes."""
import importlib.util
from pathlib import Path

EXTRACT = (Path(__file__).resolve().parents[1] / ".claude" / "operations" / "scripts"
           / "project_map_extract.py")


SCANNED = ("src", ".claude/operations/scripts")  # what security.yml runs bandit over
ROOT = Path(__file__).resolve().parents[1]


def _bidi_offenders(base, rels):
    found = []
    for rel in rels:
        for path in sorted((base / rel).rglob("*.py")):
            text = path.read_text(encoding="utf-8", errors="replace")
            if any("\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069" for c in text):
                found.append(str(path.relative_to(base)))
    return found


def test_no_scanned_source_has_raw_bidi_control_characters():
    """The guard used to read one file; bandit B613 scans every .py under these dirs."""
    assert _bidi_offenders(ROOT, SCANNED) == []


def test_the_bidi_scan_finds_a_planted_character(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "bad.py").write_text("x = '\u202e'\n", encoding="utf-8")
    (tmp_path / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    assert _bidi_offenders(tmp_path, ("src",)) == ["src/bad.py"]


def test_sanitizer_still_strips_bidi_and_zero_width():
    spec = importlib.util.spec_from_file_location("pme", EXTRACT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._BAD_CHARS.sub("", "a‮b⁦c​d") == "abcd"
