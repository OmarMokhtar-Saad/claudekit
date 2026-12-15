"""install.sh must read the source status without taking .git/index.lock."""
import os
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
INSTALL = REPO / "install.sh"
BASH = shutil.which("bash")


def _git_logging_shim(bin_dir, log):
    real = shutil.which("git")
    shim = bin_dir / "git"
    shim.write_text(
        "#!/bin/bash\n"
        'printf "%%s\\n" "$*" >> "%s"\n'
        'exec "%s" "$@"\n' % (log, real)
    )
    shim.chmod(0o755)


def test_install_reads_source_status_without_taking_the_index_lock(tmp_path):
    """install.sh used plain `git status`, which takes .git/index.lock."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "git.log"
    target = tmp_path / "target"
    target.mkdir()
    _git_logging_shim(bin_dir, log)
    env = dict(os.environ, PATH="%s:%s" % (bin_dir, os.environ["PATH"]),
               ECC_HOOK_PROFILE="standard")
    r = subprocess.run(
        [BASH, str(INSTALL), str(target), "--minimal", "--yes", "--force"],
        env=env, capture_output=True, text=True, timeout=120,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    calls = [ln.split() for ln in log.read_text().splitlines()]
    status_calls = [c for c in calls if "status" in c]
    assert status_calls, "no `git status` call was logged: the test saw nothing"
    for argv in status_calls:
        assert "--no-optional-locks" in argv[: argv.index("status")], argv
