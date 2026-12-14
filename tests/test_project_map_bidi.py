"""bandit B613 (HIGH) flags raw bidi characters in source: the sanitizer spells them as escapes."""
import importlib.util
from pathlib import Path

EXTRACT = (Path(__file__).resolve().parents[1] / ".claude" / "operations" / "scripts"
           / "project_map_extract.py")


def test_extract_source_has_no_raw_bidi_control_characters():
    text = EXTRACT.read_text(encoding="utf-8")
    assert not [c for c in text if "‪" <= c <= "‮" or "⁦" <= c <= "⁩"]


def test_sanitizer_still_strips_bidi_and_zero_width():
    spec = importlib.util.spec_from_file_location("pme", EXTRACT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._BAD_CHARS.sub("", "a‮b⁦c​d") == "abcd"
