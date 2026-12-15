"""review-risk state file: malformed entries and the repo-root state path (audit C-N4, C-N5)."""

import json

from _review_risk_helpers import rr
from src_no_test_helpers import commit, make_repo

RNG = "HEAD~1..HEAD"
STATE = (".claude", "hooks", ".state", "review-risk.json")


def _repo(tmp_path, path="docs/a.md"):
    repo = make_repo(tmp_path / "r")
    commit(repo, {path: "x\n"})
    return repo


def _write_state(repo, data):
    path = repo.joinpath(*STATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def test_lens_with_non_dict_budget_exits_0(tmp_path):
    """Old: budget 5 / lenses_used 7 crashed with an AttributeError traceback, rc 1."""
    repo = _repo(tmp_path)
    _write_state(repo, {RNG: {"budget": 5, "lenses_used": 7}})
    proc = rr(repo, ["lens", "--range", RNG, "--round", "1"], project_dir=repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "correctness"


def test_lens_with_non_dict_entry(tmp_path):
    """Old: a list entry crashed at entry.get, rc 1."""
    repo = _repo(tmp_path)
    _write_state(repo, {RNG: ["x"]})
    proc = rr(repo, ["lens", "--range", RNG, "--round", "1"], project_dir=repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "correctness"


def test_classify_over_non_dict_entry_rewrites_it(tmp_path):
    """Old: classify over a list entry crashed in record(), rc 1."""
    repo = _repo(tmp_path)
    path = _write_state(repo, {RNG: []})
    proc = rr(repo, ["classify", "--range", RNG], project_dir=repo)
    assert proc.returncode == 0, proc.stderr
    assert isinstance(json.loads(path.read_text())[RNG], dict)


def test_lens_from_subdirectory_uses_repo_root_state(tmp_path):
    """Old: lens from a subdirectory missed the root budget and created sub/.claude."""
    repo = _repo(tmp_path, "src/a.py")  # computed medium (max 3); owner flag lowers it to 2
    assert rr(repo, ["classify", "--range", RNG, "--risk", "low"]).returncode == 0
    sub = repo / "sub"
    sub.mkdir()
    proc = rr(sub, ["lens", "--range", RNG, "--round", "3"])
    assert proc.returncode == 3 and proc.stdout.strip() == "NO-LENS"
    assert not (sub / ".claude").exists()


def test_plan_mode_outside_git_still_works(tmp_path):
    """State falls back to the cwd when there is no repository."""
    plan = tmp_path / "plan.md"
    plan.write_text("Files: docs/a.md\n")
    proc = rr(tmp_path, ["classify", "--plan", str(plan)])
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path.joinpath(*STATE)).exists()
