import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from claudekit.queue import checks
from claudekit.queue.schema import to_dict
from claudekit.queue.schema_types import Batch, Queue
from claudekit.queue.store import Store
from queue_flow.helpers.fakes import NOW, make_entry

SRC = str(Path(__file__).resolve().parents[2] / "src")


def _ck(tmp_path, *argv):
    env = dict(os.environ, HOME=str(tmp_path / "home"), PYTHONPATH=SRC)
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", *argv],
                          capture_output=True, text=True, env=env, timeout=60)


def _tree(root: Path):
    return sorted((str(p), p.read_bytes() if p.is_file() else b"") for p in root.rglob("*"))


def _seed(root: Path, repo: str, *entries, batches=()) -> None:
    queue = Queue(repo=repo, batches=list(batches))
    for entry in entries:
        queue.entries.append(entry)
        checks.append_event(queue, entry, entry.state, "seed", NOW)
    Store(root, lambda: NOW)._write_unlocked(queue)


def test_empty_root_prints_empty_list_and_writes_nothing(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    out = _ck(tmp_path, "status", "--json", "--root", str(root))
    assert (out.returncode, out.stdout) == (0, "[]\n")
    assert _tree(root) == []


def test_missing_root_is_empty_and_not_created(tmp_path):
    out = _ck(tmp_path, "status", "--root", str(tmp_path / "nope"))
    assert (out.returncode, out.stdout.strip()) == (0, "queue empty")
    assert not (tmp_path / "nope").exists()


def test_status_lists_open_entries_only(tmp_path):
    root = tmp_path / "s"
    _seed(root, "alpha", make_entry(pr=1), make_entry(pr=2, state="merged"))
    _seed(root, "beta", make_entry(pr=3, state="testing"))
    rows = json.loads(_ck(tmp_path, "status", "--json", "--root", str(root)).stdout)
    assert [(r["repo"], r["pr"], r["state"]) for r in rows] == [
        ("alpha", 1, "queued"), ("beta", 3, "testing")]
    assert rows[0]["position"] is None and rows[0]["eta_s"] is None


def test_would_land_member_is_shown_as_would_land(tmp_path):
    root = tmp_path / "s"
    batch = Batch(id="b-1", base_sha="a" * 40, staging_sha="b" * 40, members=[{"pr": 1, "head_sha": "a" * 40}],
                  state="would_land", nonce="n", started_at="2026-12-20T12:00:00Z", worktree="w")
    other = replace(batch, id="b-2", state="testing", members=[{"pr": 2, "head_sha": "a" * 40}])
    _seed(root, "alpha", make_entry(pr=1, state="testing", batch_id="b-1"),
          make_entry(pr=2, state="ready", batch_id="b-2"), batches=[batch, other])
    text = _ck(tmp_path, "status", "--root", str(root)).stdout
    assert "alpha #1 would_land" in text and "alpha #2 ready" in text
    rows = json.loads(_ck(tmp_path, "status", "--json", "--root", str(root)).stdout)
    by_pr = {r["pr"]: r for r in rows}
    assert (by_pr[1]["would_land"], by_pr[1]["state"]) == (True, "testing")
    assert "would_land" not in by_pr[2]


def test_ansi_title_prints_no_escape_byte(tmp_path):
    root = tmp_path / "s"
    entry = make_entry(pr=1)
    entry.title = "\x1b[31mred"
    _seed(root, "alpha", entry)
    out = _ck(tmp_path, "status", "--root", str(root))
    assert "\x1b" not in out.stdout and "[31mred" in out.stdout


def test_show_found_missing_and_ambiguous(tmp_path):
    root = tmp_path / "s"
    _seed(root, "alpha", make_entry(pr=1), make_entry(pr=9))
    _seed(root, "beta", make_entry(pr=9))
    found = _ck(tmp_path, "show", "1", "--root", str(root))
    assert found.returncode == 0 and "alpha #1 queued" in found.stdout and "seed" in found.stdout
    assert _ck(tmp_path, "show", "5", "--root", str(root)).returncode == 1
    amb = _ck(tmp_path, "show", "9", "--root", str(root))
    assert amb.returncode == 2 and "ambiguous" in amb.stderr
    ok = _ck(tmp_path, "show", "9", "--repo", "beta", "--json", "--root", str(root))
    assert json.loads(ok.stdout)["repo"] == "beta"


def test_corrupt_and_version2_files_exit_2_with_path_untouched(tmp_path):
    root = tmp_path / "s"
    _seed(root, "good", make_entry())
    (root / "bad.json").write_bytes(b"{nope")
    (root / "v2.json").write_text(json.dumps(dict(to_dict(Queue(repo="v2")), version=2)))
    before = _tree(root)
    for repo in ("bad", "v2"):
        out = _ck(tmp_path, "status", "--repo", repo, "--root", str(root))
        assert out.returncode == 2 and f"{repo}.json" in out.stderr
    assert _tree(root) == before


def test_bad_config_role_exits_2(tmp_path):
    cfg = tmp_path / "c.json"
    cfg.write_text('{"role": "x"}')
    out = _ck(tmp_path, "status", "--config", str(cfg))
    assert out.returncode == 2 and "role" in out.stderr


def test_pro_role_shows_mirror_line(tmp_path):
    mirror = tmp_path / "m"
    _seed(mirror, "alpha", make_entry())
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"role": "pro", "mirror_dir": str(mirror)}))
    out = _ck(tmp_path, "status", "--config", str(cfg))
    assert out.returncode == 0 and "mirror: unknown" in out.stdout
