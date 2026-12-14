"""Behavioral tests for the session handoff receipt."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from claudekit import handoff_receipt as hr

REPO = Path(__file__).resolve().parent.parent


def good(**over):
    base = dict(goal="ship it", plan_path=".claude/plans/plan-x.md", plan_step="2",
                branches=["feat/x"], prs=["#12"], pending_changes=["a.py"],
                verify=["pytest -q"], next_step="run tests", head="abc")
    base.update(over)
    return hr.build(**base)


def git_repo(tmp_path):
    def run(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run("-c", "user.email=a@b", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i")
    (tmp_path / "dirty.txt").write_text("x")
    return tmp_path


def cli(root, *args):
    return subprocess.run(
        [sys.executable, "-m", "claudekit.handoff_receipt", "--root", str(root), *args],
        capture_output=True, text=True, cwd=str(REPO),
        env={"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/bin:/bin:/usr/local/bin"},
    )


def test_valid_receipt_round_trips(tmp_path):
    hr.write(tmp_path, good())
    assert hr.read(tmp_path) == good(saved_at=hr.read(tmp_path)["savedAt"])
    assert hr.receipt_path(tmp_path).parent.name == ".claude"


def test_absent_receipt_reads_none(tmp_path):
    assert hr.read(tmp_path) is None


@pytest.mark.parametrize("mutate,needle", [
    (lambda r: r.update(goal=" "), "goal"),
    (lambda r: r.update(status="DONE"), "status"),
    (lambda r: r.update(schemaVersion=99), "newer"),
    (lambda r: r.update(schemaVersion=True), "integer"),
    (lambda r: r["plan"].update(path="/etc/passwd"), "plan.path"),
    (lambda r: r["plan"].update(path="../x.md"), "plan.path"),
    (lambda r: r["plan"].update(step=""), "plan.step"),
    (lambda r: r.update(prs="#1"), "prs"),
    (lambda r: r.update(branches=[""]), "branches"),
    (lambda r: r.update(verify=[{"cmd": ""}]), "verify[0]"),
    (lambda r: r.update(verify=["pytest"]), "verify[0]"),
    (lambda r: r.update(next=""), "next"),
])
def test_validator_names_the_problem(mutate, needle):
    receipt = good()
    mutate(receipt)
    errors = hr.validate(receipt)
    assert errors and any(needle in e for e in errors)


def test_non_object_and_complete_status_without_next():
    assert hr.validate([]) == ["receipt: must be a JSON object"]
    assert hr.validate(good(status="COMPLETE", next_step="")) == []


def test_invalid_write_leaves_nothing(tmp_path):
    with pytest.raises(hr.ReceiptError):
        hr.write(tmp_path, good(goal=""))
    assert not hr.receipt_path(tmp_path).exists()
    assert not list((tmp_path / ".claude").glob(".receipt-*")) if (tmp_path / ".claude").exists() else True


def test_corrupt_receipt_raises(tmp_path):
    target = hr.receipt_path(tmp_path)
    target.parent.mkdir()
    target.write_text("{not json")
    with pytest.raises(hr.ReceiptError):
        hr.read(tmp_path)


def test_verify_commands_are_never_executed(tmp_path):
    marker = tmp_path / "pwned"
    hr.write(tmp_path, good(verify=[f"touch {marker}"]))
    hr.resume_text(hr.read(tmp_path))
    assert not marker.exists()


def test_resume_text_carries_the_fields():
    text = hr.resume_text(good())
    for part in ("ship it", "plan-x.md step 2", "feat/x", "#12", "verify: pytest -q", "next: run tests"):
        assert part in text


def test_cli_write_takes_git_facts_then_validates_and_shows(tmp_path):
    repo = git_repo(tmp_path)
    done = cli(repo, "write", "--goal", "g", "--verify", "make test", "--next", "n")
    assert done.returncode == 0, done.stderr
    data = json.loads(hr.receipt_path(repo).read_text())
    assert data["branches"] == ["main"] and len(data["head"]) == 40
    assert "dirty.txt" in data["pendingChanges"]
    assert cli(repo, "validate").stdout.strip() == "valid"
    assert "verify: make test" in cli(repo, "show").stdout


def test_cli_rejects_bad_status_and_invalid_file(tmp_path):
    bad = cli(tmp_path, "write", "--goal", "g", "--status", "NOPE")
    assert bad.returncode == 1 and "status" in bad.stderr
    assert cli(tmp_path, "validate").returncode == 1
    hr.receipt_path(tmp_path).parent.mkdir(exist_ok=True)
    hr.receipt_path(tmp_path).write_text(json.dumps({"schemaVersion": 1}))
    broken = cli(tmp_path, "validate")
    assert broken.returncode == 1 and "goal" in broken.stderr


def test_save_and_resume_commands_use_the_receipt():
    for name in ("save-session", "resume-session"):
        text = (REPO / ".claude" / "commands" / f"{name}.md").read_text()
        assert "claudekit.handoff_receipt" in text
