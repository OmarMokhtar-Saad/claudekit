"""task-checkpoint robustness: wrong-typed task files, --max bound, step lifecycle, store guard."""
import json

import pytest
from _task_checkpoint_helpers import cli, make_repo, tasks_dir

FRESH = {"CK_RESUME_STALE_DAYS": "999999"}
GOOD_STEP = {"id": "s1", "status": "done", "head": "abc", "ts": 5, "note": ""}


def write_task(project, slug, **over):
    doc = {"schema": 1, "slug": slug, "created": 10, "work_root": "/w", "prereqs": [],
           "steps": [dict(GOOD_STEP)], "next": f"do {slug}", "planned_stop": False,
           "status": "open", "plan": ""}
    doc.update(over)
    doc = {k: v for k, v in doc.items() if v is not None}
    tasks_dir(project).mkdir(parents=True, exist_ok=True)
    (tasks_dir(project) / f"{slug}.json").write_text(json.dumps(doc), encoding="utf-8")


def started(tmp_path, slug="t1", *extra):
    repo = make_repo(tmp_path / "repo")
    res = cli(tmp_path, "start", slug, "--workdir", str(repo), *extra)
    assert res.returncode == 0, res.stderr
    return repo


BAD_FILES = [
    {"created": "x"}, {"prereqs": None}, {"work_root": None},
    {"steps": [{"id": "s1", "status": "done", "head": "abc"}]}, {"steps": "nope"},
]


@pytest.mark.parametrize("over", BAD_FILES)
def test_wrong_typed_task_file_is_skipped_by_list(tmp_path, over):
    """old: created:'x' made list raise ValueError, hiding every task."""
    write_task(tmp_path, "good")
    write_task(tmp_path, "bad", **over)
    res = cli(tmp_path, "list", env=FRESH)
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == "good Resume at: do good"
    assert "skipped corrupt task file" in res.stderr


def test_wrong_typed_task_file_resume_exits_2(tmp_path):
    """old: KeyError traceback, rc 1."""
    write_task(tmp_path, "bad", prereqs=None)
    res = cli(tmp_path, "resume", "bad")
    assert res.returncode == 2 and "corrupt task file" in res.stderr


def test_max_below_one_is_rejected(tmp_path):
    """old: --max -1 silently dropped the oldest open task, --max 0 printed nothing."""
    for i in range(3):
        write_task(tmp_path, f"t{i}", created=10 + i, steps=[])
    for bad in ("-1", "0"):
        res = cli(tmp_path, "list", "--max", bad, env=FRESH)
        assert res.returncode == 2 and "--max" in res.stderr and res.stdout == ""
    res = cli(tmp_path, "list", "--max", "1", env=FRESH)
    assert res.stdout.strip() == "t2 Resume at: do t2"


def test_step_on_finished_task_is_refused(tmp_path):
    """old: a task marked done still accepted steps."""
    started(tmp_path)
    assert cli(tmp_path, "done", "t1").returncode == 0
    res = cli(tmp_path, "step", "t1", "s1")
    assert res.returncode == 3 and "finished" in res.stderr


def read_steps(tmp_path):
    return json.loads((tasks_dir(tmp_path) / "t1.json").read_text(encoding="utf-8"))


def test_repeated_step_id_refreshes_in_place(tmp_path):
    """old: appended a second entry for the same id."""
    started(tmp_path)
    for nxt in ("a", "b"):
        res = cli(tmp_path, "step", "t1", "implement", "--next", nxt)
        assert res.returncode == 0, res.stderr
    doc = read_steps(tmp_path)
    assert [s["id"] for s in doc["steps"]] == ["implement"] and doc["next"] == "b"
    assert cli(tmp_path, "step", "t1", "phase2", "--begin").returncode == 0
    assert cli(tmp_path, "step", "t1", "phase2").returncode == 0
    entries = [s for s in read_steps(tmp_path)["steps"] if s["id"] == "phase2"]
    assert len(entries) == 1 and entries[0]["status"] == "done"


def test_negative_disk_prereq_is_refused_at_start(tmp_path):
    """old: disk:-5 accepted and always passed."""
    repo = make_repo(tmp_path / "repo")
    res = cli(tmp_path, "start", "neg", "--workdir", str(repo), "--prereq", "disk:-5")
    assert res.returncode == 2 and "unknown prereq spec" in res.stderr
    assert cli(tmp_path, "start", "zero", "--workdir", str(repo),
               "--prereq", "disk:0").returncode == 0


def test_symlinked_slug_cannot_write_outside_the_store(tmp_path):
    """old behaviour with the guard removed: start created outside/new.json."""
    repo = make_repo(tmp_path / "repo")
    store = tasks_dir(tmp_path)
    store.mkdir(parents=True)
    outside = tmp_path / "outside"
    sibling = store.parent / (store.name + "-other")
    outside.mkdir()
    sibling.mkdir()
    (store / "evil.json").symlink_to(outside / "new.json")
    (store / "sib.json").symlink_to(sibling / "x.json")
    for slug, target in (("evil", outside / "new.json"), ("sib", sibling / "x.json")):
        res = cli(tmp_path, "start", slug, "--workdir", str(repo))
        assert res.returncode == 5 and "outside the task store" in res.stderr, res.stderr
        assert not target.exists()
