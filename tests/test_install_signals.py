"""install.sh must clean up its staging dir and temp files on Ctrl-C / kill, and must not
touch a live .claude it already swapped into place.

Delivery is deterministic: a PATH shim touches a marker file (recording the private TMPDIR
listing) and then sleeps; the test waits for the marker and signals the whole process group.
"""
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.serial

REPO = Path(__file__).resolve().parent.parent
INSTALL = REPO / "install.sh"
BASH = shutil.which("bash")


def _shim(bin_dir, name, trigger, marker):
    """A shim for `name` that blocks when an argument equals/contains `trigger`."""
    real = shutil.which(name)
    path = bin_dir / name
    path.write_text(
        "#!/bin/bash\n"
        'for a in "$@"; do\n'
        '  case "$a" in\n'
        "    *%s*)\n"
        # write then rename: the test signals as soon as the marker exists, so a
        # plain `> marker` let the signal kill ls mid-write (empty listing)
        '      /bin/ls -1 "$TMPDIR" > "%s.tmp" && /bin/mv "%s.tmp" "%s"\n'
        "      sleep 30\n"
        "      ;;\n"
        "  esac\n"
        "done\n"
        '"%s" "$@"\n' % (trigger, marker, marker, marker, real)
    )
    path.chmod(0o755)


def _restore_sigint():
    """Child-side: a backgrounded runner ignores SIGINT, and bash cannot trap a signal that
    was ignored on entry."""
    signal.signal(signal.SIGINT, signal.SIG_DFL)


def _env(tmp_path, bin_dir=None):
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir(exist_ok=True)
    env = dict(os.environ, TMPDIR=str(tmpdir), ECC_HOOK_PROFILE="standard")
    if bin_dir is not None:
        env["PATH"] = "%s:%s" % (bin_dir, env["PATH"])
    return env, tmpdir


def _first_install(tmp_path, target):
    env, _ = _env(tmp_path)
    r = subprocess.run(
        [BASH, str(INSTALL), str(target), "--minimal", "--force"],
        env=env, capture_output=True, text=True, timeout=120,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    (target / ".claude" / "sentinel.txt").write_text("keep me")


def _signalled_install(tmp_path, target, shim_name, trigger, sig):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "marker"
    _shim(bin_dir, shim_name, trigger, marker)
    env, tmpdir = _env(tmp_path, bin_dir)
    out_path = tmp_path / "out.txt"
    with open(out_path, "w") as out:
        proc = subprocess.Popen(
            [BASH, str(INSTALL), str(target), "--minimal", "--yes"],
            env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True,
            preexec_fn=_restore_sigint,
        )
        try:
            deadline = time.time() + 60
            while not marker.exists():
                assert proc.poll() is None, "install exited before the shim ran: " + out_path.read_text()
                assert time.time() < deadline, "shim never reached: install.sh call site moved"
                time.sleep(0.05)
            os.killpg(proc.pid, sig)
            rc = proc.wait(timeout=30)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    return rc, out_path.read_text(), marker.read_text(), tmpdir


@pytest.mark.skipif(BASH is None, reason="bash required")
@pytest.mark.parametrize("sig,code", [(signal.SIGINT, 130), (signal.SIGTERM, 143)])
def test_signal_before_swap_cleans_staging_and_temp_files(tmp_path, sig, code):
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    # git rev-parse --git-dir is the first call after ck-keep.* exists (install.sh reconcile block)
    rc, out, listing, tmpdir = _signalled_install(tmp_path, target, "git", "--git-dir", sig)
    assert "ck-keep." in listing, "signal arrived before the ck-keep temp file existed"
    assert rc == code, (rc, out)
    assert "Installation failed" in out
    assert not list(target.glob(".claude.staging.*"))
    assert not [p.name for p in tmpdir.iterdir() if p.name.startswith(("ck-skip.", "ck-keep."))]
    assert (target / ".claude" / "sentinel.txt").read_text() == "keep me"


@pytest.mark.skipif(BASH is None, reason="bash required")
def test_sigint_after_swap_keeps_new_install_and_cleans_temp_files(tmp_path):
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    # the backup-retention scan runs after the swap and the post-swap traps
    rc, out, _listing, tmpdir = _signalled_install(tmp_path, target, "ls", ".claude.bak-", signal.SIGINT)
    assert rc == 130, (rc, out)
    assert "Interrupted after the swap" in out
    assert "left untouched" not in out
    assert (target / ".claude" / "agents").is_dir()
    assert len(list(target.glob(".claude.bak-*"))) == 1
    assert not [p.name for p in tmpdir.iterdir() if p.name.startswith(("ck-skip.", "ck-keep."))]


@pytest.mark.skipif(BASH is None, reason="bash required")
def test_sigint_reaches_install_even_when_the_runner_ignores_it(tmp_path):
    """Old behaviour: under a backgrounded runner SIGINT was inherited as SIG_IGN, install.sh
    never saw the INT and the case failed."""
    old = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        target = tmp_path / "proj"
        target.mkdir()
        _first_install(tmp_path, target)
        rc, out, _listing, tmpdir = _signalled_install(
            tmp_path, target, "ls", ".claude.bak-", signal.SIGINT)
        assert rc == 130, (rc, out)
        assert "Interrupted after the swap" in out
        assert len(list(target.glob(".claude.bak-*"))) == 1
        assert not [p.name for p in tmpdir.iterdir() if p.name.startswith(("ck-skip.", "ck-keep."))]
    finally:
        signal.signal(signal.SIGINT, old)
