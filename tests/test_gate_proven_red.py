"""Every blocking hook is proven red on a known-bad fixture, or allow-listed with a reason."""

import json

import pytest
from gate_red_cases import ALLOWED, PROOFS
from gate_red_proof import blocking_hooks, prove_red, run_gate, unproven


@pytest.mark.parametrize("hook", sorted(PROOFS))
def test_gate_fails_on_known_bad_fixture(hook):
    payload, env, expect = PROOFS[hook]
    prove_red(hook, payload, env=env, expect=expect)


def test_no_blocking_hook_lacks_a_red_proof():
    missing = unproven(blocking_hooks(), PROOFS, ALLOWED)
    assert not missing, f"blocking hooks with no red proof or allow-list reason: {missing}"


def test_allow_list_only_shrinks():
    both = sorted(set(ALLOWED) & set(PROOFS))
    stale = sorted(set(ALLOWED) - blocking_hooks())
    assert not both, f"proven now, remove from ALLOWED: {both}"
    assert not stale, f"not blocking hooks, remove from ALLOWED: {stale}"


def test_prove_red_rejects_a_gate_that_passes():
    with pytest.raises(AssertionError, match="expected exit 2"):
        prove_red("block-no-verify.sh", {"command": "ls -la"})


def test_prove_red_rejects_a_wrong_reason():
    with pytest.raises(AssertionError, match="lacks"):
        prove_red("block-no-verify.sh", {"command": "git commit --no-verify"}, expect="zzz-no-such")


def test_unproven_names_a_new_gate():
    assert unproven({"new-gate.py"}, PROOFS, ALLOWED) == ["new-gate.py"]


def _registry(tmp_path, rows):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name, _tier, body in rows:
        (hooks / name).write_text(body)
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps({"events": {"PreToolUse": [
        {"id": n, "file": n, "tier": t} for n, t, _ in rows]}}))
    return reg, hooks, tmp_path / "no-settings.json"


def test_blocking_hooks_selects_by_registry_tier(tmp_path):
    """Old behaviour: selection regexed the source for `exit 2`, so a deny()-only hook was missed
    and an advisory hook with a real `return 2` path was forced into ALLOWED."""
    reg, hooks, settings = _registry(tmp_path, [
        ("deny_only.py", "blocking", "deny('no')\n"),
        ("advisory.py", "advisory", "# exit 2\nimport sys\nsys.exit(2)\n"),
    ])
    assert blocking_hooks(reg, hooks, settings) == {"deny_only.py"}


def test_blocking_hooks_adds_settings_only_exit_2_files(tmp_path):
    reg, hooks, settings = _registry(tmp_path, [("a.py", "advisory", "pass\n")])
    (hooks / "disp.sh").write_text("exit 2\n")
    (hooks / "quiet.sh").write_text("exit 0\n")
    settings.write_text('{"hooks": ".claude/hooks/disp.sh .claude/hooks/quiet.sh"}')
    assert blocking_hooks(reg, hooks, settings) == {"disp.sh"}


def test_run_gate_is_hermetic_to_profile():
    assert run_gate("block-no-verify.sh", {"command": "ls"}).returncode == 0
