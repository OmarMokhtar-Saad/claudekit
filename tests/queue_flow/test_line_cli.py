import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from queue_flow.helpers.fakes import iso_ago, make_entry, seed_queue

ROOT = Path(__file__).resolve().parents[2]
SRC = str(ROOT / "src")
TEMPLATE = ROOT / "templates" / "statusline" / "queue-line.sh"


def _ck(tmp_path, *argv):
    env = dict(os.environ, HOME=str(tmp_path / "home"), PYTHONPATH=SRC)
    return subprocess.run([sys.executable, "-m", "claudekit.cli.main", "queue", *argv],
                          capture_output=True, text=True, env=env, timeout=60)


def _tree(root: Path):
    return sorted((str(p), p.read_bytes() if p.is_file() else b"") for p in root.rglob("*"))


def test_missing_root_prints_nothing_and_is_not_created(tmp_path):
    out = _ck(tmp_path, "line", "--root", str(tmp_path / "none"))
    assert (out.returncode, out.stdout) == (0, "")
    assert not (tmp_path / "none").exists()


def test_empty_root_is_untouched(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    out = _ck(tmp_path, "line", "--root", str(root))
    assert (out.returncode, out.stdout) == (0, "")
    assert _tree(root) == []


def test_one_testing_entry_prints_exact_line_and_writes_nothing(tmp_path):
    root = tmp_path / "state"
    seed_queue(root, "demo", [make_entry(pr=12, state="testing")])
    before = _tree(root)
    out = _ck(tmp_path, "line", "--root", str(root))
    assert (out.returncode, out.stdout) == (0, "demo #12 testing\n")
    assert _tree(root) == before


def test_mirror_role_via_config_shows_air_copy(tmp_path):
    mirror = tmp_path / "mirror"
    seed_queue(mirror, "demo", [make_entry(pr=12, state="testing")], mirror_at=iso_ago(10 * 86400))
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"role": "pro", "mirror_dir": str(mirror)}))
    out = _ck(tmp_path, "line", "--config", str(cfg))
    assert (out.returncode, out.stdout) == (0, "demo #12 testing · (Air copy 999m+ old)\n")
    out = _ck(tmp_path, "line", "--root", str(mirror))
    assert (out.returncode, out.stdout) == (0, "demo #12 testing\n")


def test_default_config_absent_prints_nothing_and_creates_nothing(tmp_path):
    out = _ck(tmp_path, "line")
    assert (out.returncode, out.stdout) == (0, "")
    assert not (tmp_path / "home" / ".claude").exists()


def test_malformed_config_is_exit_2(tmp_path):
    cfg = tmp_path / "bad-config.json"
    cfg.write_text("{nope")
    out = _ck(tmp_path, "line", "--config", str(cfg))
    assert out.returncode == 2 and out.stdout == "" and "bad-config.json" in out.stderr


def test_corrupt_state_file_prints_unreadable(tmp_path):
    root = tmp_path / "state"
    root.mkdir()
    (root / "demo.json").write_text("{not json")
    out = _ck(tmp_path, "line", "--root", str(root))
    assert (out.returncode, out.stdout) == (0, "queue unreadable\n")
    assert "demo.json" in out.stderr


def test_json_flag_only_where_it_belongs(tmp_path):
    root = tmp_path / "state"
    assert _ck(tmp_path, "line", "--json", "--root", str(root)).returncode == 2
    assert _ck(tmp_path, "status", "--json", "--root", str(root)).returncode == 0
    seed_queue(root, "demo", [make_entry(pr=3)])
    assert _ck(tmp_path, "show", "3", "--json", "--repo", "demo", "--root", str(root)).returncode == 0


def _stub(tmp_path, body):
    path = tmp_path / "stub.sh"
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def _run_template(stub, *args):
    env = dict(os.environ, CK_BIN=stub)
    return subprocess.run(["sh", str(TEMPLATE), *args], capture_output=True, text=True, env=env,
                          timeout=30)


def test_template_forwards_args_and_prints_stub_output(tmp_path):
    out = _run_template(_stub(tmp_path, 'echo "LINE $*"'), "--repo", "x")
    assert (out.returncode, out.stdout) == (0, "LINE queue line --repo x\n")


def test_template_swallows_failures(tmp_path):
    out = _run_template(_stub(tmp_path, "exit 3"))
    assert (out.returncode, out.stdout) == (0, "")
    missing = _run_template(str(tmp_path / "missing"))
    assert (missing.returncode, missing.stdout) == (0, "")


def test_template_is_shellcheck_clean():
    exe = shutil.which("shellcheck")
    if exe is None:
        if os.environ.get("CI"):
            pytest.fail("shellcheck is required in CI")
        pytest.skip("shellcheck not installed")
    done = subprocess.run([exe, str(TEMPLATE)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout
