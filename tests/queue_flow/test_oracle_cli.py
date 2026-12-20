"""``ck queue oracle`` read paths: report exit codes, config resolution, preflight."""
from __future__ import annotations

import json

from tests.queue_flow.helpers.oracle_rig import ck, ent, write_config, write_journal

MANY = [ent(n) for n in range(10)]


def test_pass_exits_zero_with_json(tmp_path):
    write_journal(tmp_path, MANY)
    res = ck(tmp_path, "--root", str(tmp_path), "--repo", "r", "--json")
    data = json.loads(res.stdout)
    assert (res.returncode, data["g1"], data["counted"]) == (0, "PASS", 10)


def test_mismatch_exits_one(tmp_path):
    write_journal(tmp_path, MANY + [ent(99, "mismatch", exit=1)])
    res = ck(tmp_path, "--root", str(tmp_path), "--repo", "r")
    assert res.returncode == 1 and "FAIL" in res.stdout


def test_corrupt_journal_exits_two(tmp_path):
    path = write_journal(tmp_path, MANY)
    path.write_text("{broken")
    res = ck(tmp_path, "--root", str(tmp_path), "--repo", "r")
    assert res.returncode == 2 and "queue oracle" in res.stderr


def test_text_output_has_the_figures(tmp_path):
    write_journal(tmp_path, [ent(1, flake=True), ent(2, "unresolved", note="suite_timeout")])
    out = ck(tmp_path, "--root", str(tmp_path), "--repo", "r").stdout
    for word in ("days", "counted", "mismatches", "flakes", "blocked_by", "suite_timeout"):
        assert word in out


def test_missing_default_config_exits_two_naming_the_path(tmp_path):
    missing = tmp_path / "nope.json"
    res = ck(tmp_path, "--config", str(missing), "--repo", "r")
    assert res.returncode == 2 and str(missing) in res.stderr and "--root" in res.stderr


def test_role_pro_reads_the_mirror_and_air_reads_state(tmp_path):
    write_journal(tmp_path / "mirror", MANY)
    write_journal(tmp_path / "state", [ent(1)])
    pro = ck(tmp_path, "--config", str(write_config(tmp_path, "pro")), "--repo", "r", "--json")
    assert json.loads(pro.stdout)["counted"] == 10
    air = ck(tmp_path, "--config", str(write_config(tmp_path, "air")), "--repo", "r", "--json")
    assert json.loads(air.stdout)["counted"] == 1


def test_role_pro_refuses_restart(tmp_path):
    write_journal(tmp_path / "mirror", MANY)
    res = ck(tmp_path, "restart", "--yes", "--config", str(write_config(tmp_path, "pro")),
             "--repo", "r")
    assert res.returncode == 2 and "not_air" in res.stderr


def test_preflight_exit_codes(tmp_path):
    cfg = tmp_path / "runner.json"
    cfg.write_text(json.dumps({"repo_dir": str(tmp_path), "suite_timeout_s": 1800}))
    low = ck(tmp_path, "preflight", "--root", str(tmp_path), "--repo", "r",
             "--runner-config", str(cfg))
    assert low.returncode == 1 and "1800" in low.stdout
    cfg.write_text(json.dumps({"repo_dir": str(tmp_path), "suite_timeout_s": 7200}))
    assert ck(tmp_path, "preflight", "--root", str(tmp_path), "--repo", "r",
              "--runner-config", str(cfg)).returncode == 0
    skip = ck(tmp_path, "preflight", "--root", str(tmp_path), "--repo", "r",
              "--runner-config", str(tmp_path / "none.json"))
    assert skip.returncode == 0 and "skipped" in skip.stdout
