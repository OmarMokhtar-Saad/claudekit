"""Every blocking hook is proven red on a known-bad fixture, or allow-listed with a reason."""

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


def test_run_gate_is_hermetic_to_profile():
    assert run_gate("block-no-verify.sh", {"command": "ls"}).returncode == 0
