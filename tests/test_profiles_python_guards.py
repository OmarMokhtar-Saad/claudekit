"""Scanner coverage for the Python `ECC_HOOK_PROFILE` guard forms (`claudekit.profiles`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from claudekit import profiles as prof  # noqa: E402

NAMES = ["minimal", "standard", "strict"]


def _scan(tmp_path, body):
    hook = tmp_path / "hook.py"
    hook.write_text(body, encoding="utf-8")
    return prof.scan_hook_guards(hook, NAMES)


def _noteq(get_call):
    return ("import os\ndef main():\n"
            f"    if os.environ.{get_call} != \"strict\":\n        return 0\n")


def test_noteq_with_standard_default_is_off_except_target(tmp_path):
    modes, unknown = _scan(tmp_path, _noteq('get("ECC_HOOK_PROFILE", "standard")'))
    assert modes == {"minimal": "off", "standard": "off", "strict": "on"}
    assert unknown == []


def test_noteq_without_default_is_reported(tmp_path):
    _, unknown = _scan(tmp_path, _noteq('get("ECC_HOOK_PROFILE")'))
    assert unknown and "unrecognised" in unknown[0]


def test_noteq_with_other_default_is_reported(tmp_path):
    _, unknown = _scan(tmp_path, _noteq('get("ECC_HOOK_PROFILE", "minimal")'))
    assert unknown


def test_noteq_with_keyword_default_is_reported(tmp_path):
    _, unknown = _scan(tmp_path, _noteq('get("ECC_HOOK_PROFILE", default="standard")'))
    assert unknown


def test_noteq_inside_blocking_enabled_still_advisory(tmp_path):
    body = ("import os\ndef blocking_enabled():\n"
            "    return os.environ.get(\"ECC_HOOK_PROFILE\") != \"minimal\"\n")
    modes, unknown = _scan(tmp_path, body)
    assert modes == {"minimal": "advisory", "standard": "on", "strict": "on"}
    assert unknown == []
