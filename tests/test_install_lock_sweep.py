"""install.sh: the lock holder survives a leftover it cannot delete.

A losing taker can write its pid into the takeover mutex while the winner sweeps it, so the
winner's `rm -rf` fails with "Directory not empty". Under `set -e` that killed the winner:
every racing install exited and nothing was installed.
"""
import shutil
import subprocess

import pytest
from test_install_lock import BASH, INSTALL, _env

pytestmark = pytest.mark.skipif(BASH is None, reason="bash required")

RM_SHIM = """#!/bin/bash
for a in "$@"; do
  if [[ "$a" == *.claude.install.lock.takeover ]]; then
    echo "$a" >> "{seen}"
    echo "rm: $a: Directory not empty" >&2
    exit 1
  fi
done
exec "{real}" "$@"
"""


def test_winner_installs_when_a_loser_refills_the_mutex_during_the_sweep(tmp_path):
    target = tmp_path / "proj"
    (target / ".claude.install.lock.takeover").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    seen = tmp_path / "seen"
    shim = bin_dir / "rm"
    shim.write_text(RM_SHIM.format(seen=seen, real=shutil.which("rm")))
    shim.chmod(0o755)
    env, _ = _env(tmp_path, bin_dir)
    r = subprocess.run([BASH, str(INSTALL), str(target), "--minimal", "--force"],
                       env=env, capture_output=True, text=True, timeout=120)
    assert seen.exists(), "the sweep never tried to delete the mutex"
    assert r.returncode == 0, r.stdout + r.stderr
    assert (target / ".claude").is_dir()
    assert not (target / ".claude.install.lock").exists()
