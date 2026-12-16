"""ce2-hooks A-F7: read-dedupe joins the ECC_HOOK_PROFILE system."""

import sys

import pytest
from read_dedupe_helpers import ROOT, hint_of, read, run_hook

sys.path.insert(0, str(ROOT / "src"))
from claudekit import profiles  # noqa: E402


def _three(tmp_path, profile):
    call = read("/x/f.py", 1, 100)
    return [run_hook(tmp_path, *call, env={"ECC_HOOK_PROFILE": profile}) for _ in range(3)]


def test_read_dedupe_silent_under_minimal(tmp_path):
    """Old: the hint was still emitted under ECC_HOOK_PROFILE=minimal."""
    for result in _three(tmp_path, "minimal"):
        assert result.returncode == 0 and result.stdout == ""
    assert not (tmp_path / ".claude" / "hooks" / ".state").exists()


@pytest.mark.parametrize("profile", ["standard", "strict", "Minimal"])
def test_read_dedupe_active_outside_exact_minimal(tmp_path, profile):
    results = _three(tmp_path, profile)
    assert hint_of(results[2]) != ""


def test_read_dedupe_is_declared_and_described():
    assert "read-dedupe" in profiles.GUARDED_HOOKS
    minimal = profiles.resolve(ROOT, "minimal", env={})
    standard = profiles.resolve(ROOT, "standard", env={})
    assert minimal.value("hooks", "read-dedupe") == "off"
    assert standard.value("hooks", "read-dedupe") == "on"
    assert profiles.check_declarations(ROOT) == []
