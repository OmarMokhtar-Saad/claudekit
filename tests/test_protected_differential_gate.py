"""The protected-file differential gate exists, CI runs it, and it catches a regression."""
import os
import shutil
import subprocess
import sys

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")
PROTECTED_GUARD = os.path.join(".claude", "operations", "scripts", "shared.py")


def test_the_protected_guard_has_a_differential_gate_and_it_is_wired():
    """The REJECT->ALLOW banner covered only ONE of the repo's two deny-decisions.

    `check-validator-differential.py` pins MODULE_PATH to the command validator, so
    `shared.is_protected_file` -- the guard deciding whether an ops config may delete
    a file -- had no differential gate, and the first change to widen it passed CI
    green. Asserted on the CI file as well as the script's existence: a gate that
    exists but is not run is not a gate.
    """
    script = os.path.join(REPO_ROOT, "scripts", "check-protected-differential.py")
    assert os.path.isfile(script), "the protected-file differential gate is missing"
    assert os.access(script, os.X_OK), "gate is not executable"

    with open(os.path.join(REPO_ROOT, ".github", "workflows", "ci.yml"),
              encoding="utf-8") as fh:
        ci = fh.read()
    assert "check-protected-differential.py" in ci, "gate exists but CI never runs it"
    assert "--require-baseline" in ci.split("check-protected-differential.py")[1][:120], (
        "gate runs without --require-baseline, so an unresolvable baseline passes it")


def _differential_gate_repo(root):
    """A throwaway repo holding the real gate and guard: `main`, plus one commit on top.

    The gate finds its repo from its own path, so a copy never reads this checkout.
    """
    for rel in ("scripts/check-protected-differential.py", PROTECTED_GUARD):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(REPO_ROOT, rel), root / rel)
    commit = ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
              "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-q"]
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], [*commit, "-m", "base"],
                 ["checkout", "-q", "-b", "change"],
                 # The gate skips when the baseline is HEAD itself.
                 [*commit, "--allow-empty", "-m", "change"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, timeout=60)
    return root


def _run_differential_gate(root):
    return subprocess.run(
        [sys.executable, str(root / "scripts" / "check-protected-differential.py"),
         "--baseline", "main", "--require-baseline"],
        capture_output=True, text=True, cwd=root, timeout=120)


def test_the_protected_differential_gate_catches_an_identity_doc_regression(tmp_path):
    """The gate must pass on the real guard and FAIL once an identity document loses
    protection. The guard is mutated in a copy: rewriting the live file made
    `test_eval_replay.py`, which fingerprints that folder, fail at random in another worker.
    """
    root = _differential_gate_repo(tmp_path)
    clean = _run_differential_gate(root)
    assert clean.returncode == 0, clean.stdout + clean.stderr

    shared = root / PROTECTED_GUARD
    original = shared.read_text(encoding="utf-8")
    assert '    "README.md",\n' in original
    shared.write_text(original.replace('    "README.md",\n', "", 1), encoding="utf-8")

    result = _run_differential_gate(root)
    assert result.returncode != 0, (
        "an identity document lost protection and the gate passed:\n" + result.stdout)
    assert "README.md" in result.stdout
