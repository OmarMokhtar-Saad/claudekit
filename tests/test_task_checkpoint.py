"""Pure logic of task-checkpoint.py: store, slugs, stale ordering, concurrency."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from _task_checkpoint_helpers import ROOT, cli, load_module, make_repo, tasks_dir

tc = load_module()
DAY = 86400


def test_schema_round_trip(tmp_path):
    repo = make_repo(tmp_path / "repo")
    assert cli(tmp_path, "start", "t1", "--workdir", str(repo), "--plan", "p.md").returncode == 0
    assert cli(tmp_path, "step", "t1", "s1", "--note", "n", "--next", "go").returncode == 0
    data = json.loads((tasks_dir(tmp_path) / "t1.json").read_text())
    assert data["schema"] == 1 and data["slug"] == "t1" and data["status"] == "open"
    assert data["next"] == "go" and data["plan"] == "p.md"
    step = data["steps"][0]
    assert step["id"] == "s1" and step["status"] == "done" and step["note"] == "n"
    assert len(step["head"]) == 40 and tc.load(str(tasks_dir(tmp_path) / "t1.json")) == data


def test_atomic_write_survives_sigkilled_writer(tmp_path):
    target = tmp_path / "x.json"
    target.write_text("original", encoding="utf-8")
    code = (
        "import os, signal, sys\n"
        f"sys.path.insert(0, {str(ROOT / '.claude' / 'operations' / 'scripts')!r})\n"
        "import atomic_io\n"
        "os.replace = lambda *a: os.kill(os.getpid(), signal.SIGKILL)\n"
        f"atomic_io.atomic_write_text({str(target)!r}, 'new')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code])
    assert proc.returncode != 0
    assert target.read_text(encoding="utf-8") == "original"


@pytest.mark.parametrize("slug", ["../x", "/abs", "a/b", "", "a" * 65, "Upper", "a..b"])
def test_bad_slug_exits_5_and_writes_nothing(tmp_path, slug):
    repo = make_repo(tmp_path / "repo")
    res = cli(tmp_path, "start", slug, "--workdir", str(repo))
    assert res.returncode == 5, res.stderr
    assert not tasks_dir(tmp_path).exists() or not list(tasks_dir(tmp_path).iterdir())
    assert not (tmp_path / "x.json").exists()


def task(slug, last, nxt="n", status="open"):
    return {"schema": 1, "slug": slug, "created": last, "steps": [], "next": nxt,
            "status": status}


def test_pick_orders_by_last_activity_and_limits():
    tasks = [task("old", 100), task("new", 900), task("mid", 500),
             task("fin", 999, status="finished")]
    lines = tc.pick_unfinished(tasks, 1000, 7)
    assert [ln.split()[0] for ln in lines] == ["new", "mid", "old"]
    assert len(tc.pick_unfinished(tasks, 1000, 7, 2)) == 2


def test_stale_marker_at_exact_day_boundary():
    now = 100 * DAY
    assert not tc.classify_stale(now - 7 * DAY, now, 7)
    assert tc.classify_stale(now - 7 * DAY - 1, now, 7)
    line = tc.pick_unfinished([task("a", now - 8 * DAY)], now, 7)[0]
    assert line == "a [stale] Resume at: n"


def test_stale_days_env_overrides_default(tmp_path):
    repo = make_repo(tmp_path / "repo")
    cli(tmp_path, "start", "t1", "--workdir", str(repo), env={"CK_TASK_NOW": "1000"})
    later = {"CK_TASK_NOW": str(1000 + 2 * DAY)}
    assert "[stale]" not in cli(tmp_path, "list", env=later).stdout
    assert "[stale]" in cli(tmp_path, "list", env={**later, "CK_RESUME_STALE_DAYS": "1"}).stdout


def test_two_slugs_concurrently_do_not_overwrite(tmp_path):
    repo = make_repo(tmp_path / "repo")
    with ThreadPoolExecutor(2) as pool:
        runs = list(pool.map(lambda s: cli(tmp_path, "start", s, "--workdir", str(repo)),
                             ["aa", "bb"]))
    assert [r.returncode for r in runs] == [0, 0]
    assert sorted(p.name for p in tasks_dir(tmp_path).glob("*.json")) == ["aa.json", "bb.json"]


def test_two_writers_to_one_slug_both_land(tmp_path):
    repo = make_repo(tmp_path / "repo")
    cli(tmp_path, "start", "one", "--workdir", str(repo))
    with ThreadPoolExecutor(4) as pool:
        runs = list(pool.map(lambda s: cli(tmp_path, "step", "one", s), ["s1", "s2", "s3", "s4"]))
    assert [r.returncode for r in runs] == [0] * 4, [r.stderr for r in runs]
    data = json.loads((tasks_dir(tmp_path) / "one.json").read_text())
    assert sorted(s["id"] for s in data["steps"]) == ["s1", "s2", "s3", "s4"]
    assert not [p for p in os.listdir(tasks_dir(tmp_path)) if p.endswith(".tmp")]
