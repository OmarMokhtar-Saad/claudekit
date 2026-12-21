"""The ``checks_script`` config key: off by default, a scripts/ path or nothing."""
from __future__ import annotations

import pytest

from claudekit.queue.runner_config import ConfigError
from claudekit.queue.runner_work import Worker
from queue_flow.helpers.runner_fakes import BATCH, NONCE, START_PID, make_runner

SHAPE = ["-q", "-rfE", "-p", "no:cacheprovider"]


def test_checks_script_defaults_off(tmp_path):
    assert make_runner(tmp_path).cfg.checks_script == ""


@pytest.mark.parametrize("value", ["", "scripts/ci-checks.py"])
def test_checks_script_accepts_a_scripts_path(tmp_path, value):
    assert make_runner(tmp_path, checks_script=value).cfg.checks_script == value


@pytest.mark.parametrize("value", [
    "scripts/../x.py", "scripts/a..b.py", "/scripts/a.py", "tools/a.py", "scripts/sub/a.py",
    "scripts/a.sh", "scripts/a.py\n", None, 3])
def test_checks_script_rejects_dotdot_absolute_and_other_dirs(tmp_path, value):
    with pytest.raises(ConfigError, match="checks_script must be empty or a scripts/ path"):
        make_runner(tmp_path, checks_script=value)


def test_checks_off_changes_no_spawn_argv(tmp_path):
    rig = make_runner(tmp_path)
    job = rig.write_job()
    assert rig.lock.acquire(BATCH, NONCE, "start", START_PID, 120).status == "acquired"
    Worker(rig.work_deps()).run(job)
    assert [c["argv"] for c in rig.spawn.calls] == [
        ["caffeinate", "-i", "-w", str(START_PID)],
        [rig.cfg.python, "-m", "pytest", "tests/", *SHAPE]]
