"""fleet-sync carry helpers on bad input: non-UTF-8 files and stacks with no checklist line."""
import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / ".claude" / "operations" / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


carry = _load("fleet_sync_carry")
BAD = b'{"model": "\xff\xfe"}\n'


def test_non_utf8_code_reviewer_is_skipped(tmp_path):
    """Old: a non-UTF-8 code-reviewer.md raised UnicodeDecodeError out of the helper."""
    path = tmp_path / "code-reviewer.md"
    path.write_bytes(b"# reviewer \xff\xfe\n")
    for dry in (True, False):
        key, line = carry.carry_routing_lines(str(path), ["python"], dry)
        assert key == "skipped" and "not valid UTF-8" in line
    assert path.read_bytes() == b"# reviewer \xff\xfe\n"


def test_non_utf8_settings_is_skipped_live_and_dry(tmp_path):
    """Old: a non-UTF-8 settings.json raised UnicodeDecodeError in both modes."""
    (tmp_path / ".claude").mkdir()
    path = tmp_path / ".claude" / "settings.json"
    path.write_bytes(BAD)
    for dry in (True, False):
        key, line = carry.carry_autocompact_window(str(tmp_path), 150000, dry)
        assert key == "skipped" and "not valid UTF-8" in line
    assert path.read_bytes() == BAD


def test_unknown_stack_does_not_keyerror(tmp_path):
    """Old: a stack with no checklist line (private config {"r": ["go"]}) raised KeyError."""
    path = tmp_path / "code-reviewer.md"
    path.write_text("# r\n\n" + carry.ROUTING_ANCHOR + "\n", encoding="utf-8")
    key, _ = carry.carry_routing_lines(str(path), ["go"], True)
    assert key in ("edited", "skipped")


def test_two_anchors_are_refused_not_edited(tmp_path):
    """Gap C-FS1: a code-reviewer.md with the anchor twice is refused as ambiguous, untouched."""
    path = tmp_path / "code-reviewer.md"
    body = "# r\n\n" + carry.ROUTING_ANCHOR + "\n\n" + carry.ROUTING_ANCHOR + "\n"
    path.write_text(body, encoding="utf-8")
    for dry in (True, False):
        key, line = carry.carry_routing_lines(str(path), ["python"], dry)
        assert key == "skipped" and "ambiguous" in line
    assert path.read_text(encoding="utf-8") == body


def test_missing_anchor_is_skipped(tmp_path):
    path = tmp_path / "code-reviewer.md"
    path.write_text("# r\n\nno anchor here\n", encoding="utf-8")
    key, line = carry.carry_routing_lines(str(path), ["python"], False)
    assert key == "skipped" and "anchor not found" in line
    assert path.read_text(encoding="utf-8") == "# r\n\nno anchor here\n"
