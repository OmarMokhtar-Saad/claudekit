"""handoff_receipt edges: porcelain parsing, version bounds, the 200-item caps, renames."""
import subprocess

import pytest

from claudekit import handoff_receipt as hr


def repo(tmp_path):
    def run(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=a@b", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)
    run("init", "-q", "-b", "main")
    run.__dict__["root"] = tmp_path
    return run


def commit_files(run, *names):
    for name in names:
        (run.root / name).write_text("v1", encoding="utf-8")
    run("add", "-A")
    run("commit", "-q", "-m", "c")


def test_first_unstaged_path_keeps_its_first_letter(tmp_path):
    """old: pendingChanges was ['ar.py'] for ' M bar.py'."""
    run = repo(tmp_path)
    commit_files(run, "bar.py", "foo.py")
    (tmp_path / "bar.py").write_text("v2", encoding="utf-8")
    assert hr.git_facts(tmp_path)["pending"] == ["bar.py"]
    (tmp_path / "foo.py").write_text("v2", encoding="utf-8")
    assert hr.git_facts(tmp_path)["pending"] == ["bar.py", "foo.py"]


def good():
    return hr.build(goal="ship", plan_path="", plan_step="", branches=["b"], prs=["#1"],
                    pending_changes=["a.py"], verify=["pytest -q"], next_step="go", head="abc")


def test_schema_version_just_above_supported_is_refused():
    """old test used 99; a bound shifted by one still refused it."""
    receipt = good()
    receipt["schemaVersion"] = hr.SCHEMA_VERSION + 1
    assert any("newer" in e for e in hr.validate(receipt))
    receipt["schemaVersion"] = 0
    assert any(">= 1" in e for e in hr.validate(receipt))
    receipt["schemaVersion"] = hr.SCHEMA_VERSION
    assert hr.validate(receipt) == []


@pytest.mark.parametrize("key", ["branches", "prs", "pendingChanges", "verify"])
def test_item_cap_boundary(key):
    """old: a cap of 201 was never noticed."""
    receipt = good()
    make = (lambda i: {"cmd": f"c{i}"}) if key == "verify" else (lambda i: f"x{i}")
    receipt[key] = [make(i) for i in range(200)]
    assert hr.validate(receipt) == []
    receipt[key] = [make(i) for i in range(201)]
    assert any("more than 200 items" in e for e in hr.validate(receipt))


def test_git_facts_caps_pending_at_200(tmp_path):
    run = repo(tmp_path)
    commit_files(run, "seed.txt")
    for i in range(201):
        (tmp_path / f"u{i:03}.txt").write_text("x", encoding="utf-8")
    assert len(hr.git_facts(tmp_path)["pending"]) == 200


def test_staged_rename_reports_the_new_path(tmp_path):
    """rename lines were untested; split(...)[0] would report the old path."""
    run = repo(tmp_path)
    commit_files(run, "old.txt")
    run("mv", "old.txt", "new.txt")
    assert hr.git_facts(tmp_path)["pending"] == ["new.txt"]
