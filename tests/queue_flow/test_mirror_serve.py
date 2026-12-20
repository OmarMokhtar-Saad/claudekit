"""mirror-serve: the forced-command validator and serve() wiring."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from claudekit.queue import mirror_serve as ms

# Recorded 2026-12-20 on the Pro: `/usr/bin/rsync -a --delete -e <shim> host:/some/dir/ <dest>/`
# (openrsync, protocol 29) made the shim receive these args after `host`:
RECORDED = "rsync --server --sender --delete-before -g -l -o -p -D -r -t --dirs . {d}/"
RSYNC3 = "rsync --server --sender -logDtpre.iLsfxCIvu --numeric-ids . {d}/"


@pytest.fixture()
def sdir(tmp_path):
    d = os.path.realpath(str(tmp_path / "state"))
    os.mkdir(d)
    return d


def run_serve(cmd, d, exists=lambda p: p == "/usr/bin/rsync"):
    calls, errs = [], []
    env = {} if cmd is None else {"SSH_ORIGINAL_COMMAND": cmd}
    rc = ms.serve(env, d, lambda b, a, e: calls.append((b, a, e)) or 0, errs.append, exists)
    return rc, calls, errs


def test_recorded_invocation_is_accepted(sdir):
    rc, calls, _ = run_serve(RECORDED.format(d=sdir), sdir)
    assert rc == 0 and len(calls) == 1
    binary, argv, env = calls[0]
    assert binary == "/usr/bin/rsync"
    assert argv == ["/usr/bin/rsync", "--server", "--sender", "--delete-before", "-g", "-l", "-o",
                    "-p", "-D", "-r", "-t", "--dirs", ".", sdir + "/"]
    assert env == {"PATH": "/usr/bin:/bin", "LANG": "C"}


def test_rsync3_cluster_with_L_after_e_is_accepted(sdir):
    rc, calls, _ = run_serve(RSYNC3.format(d=sdir), sdir)
    assert rc == 0 and calls[0][1][3] == "-logDtpre.iLsfxCIvu"


def test_dir_without_trailing_slash_is_canonicalised(sdir):
    _, calls, _ = run_serve("rsync --server --sender -r . " + sdir, sdir)
    assert calls[0][1][-1] == sdir + "/"


@pytest.mark.parametrize("cmd", [
    None, "", "   ", "bash -c id", "rsync --server . {d}/", "rsync --server --sender -r . /",
    "rsync --server --sender -r . {d}/..", "rsync --server --sender -r . {d}-sibling/",
    "rsync --server --sender -r . {d}/inbox", "rsync --server --sender -r . relative/",
    "rsync --server --sender --rsh=sh . {d}/", "rsync --server --sender -e sh . {d}/",
    "rsync --server --sender --files-from=/etc/passwd . {d}/",
    "rsync --server --sender --daemon . {d}/", "rsync --server --sender --write-batch=x . {d}/",
    "rsync --server --sender -logDtprL . {d}/", "rsync --server --sender -k . {d}/",
    "rsync --server --sender -r . {d}/ ; id", "rsync --server --sender -r . {d}/ extra",
    "rsync --server --sender --bogus . {d}/", "rsync --server --sender --temp-dir=/x . {d}/",
    "rsync --server --sender --timeout=1x . {d}/", "rsync --server --sender -r {d}/",
    "rsync --server --sender -r . {d}/ '", "rsync --sender --server -r . {d}/",
    "/bin/sh -c 'rsync --server --sender -r . {d}/'", "rsync --server --sender -e.iL -r -L . {d}/",
])
def test_denied(sdir, cmd):
    rc, calls, errs = run_serve(cmd.format(d=sdir) if cmd else cmd, sdir)
    assert rc == 126 and calls == [] and len(errs) == 1


def test_symlinked_dir_denied(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    rc, calls, _ = run_serve("rsync --server --sender -r . %s/" % link, str(link))
    assert rc == 126 and calls == []


def test_relative_and_root_dir_denied():
    for d in ("rel", "/", "/a/../b"):
        assert run_serve("rsync --server --sender -r . %s/" % d, d)[0] == 126


def test_missing_rsync_is_127_not_exec(sdir):
    rc, calls, _ = run_serve(RECORDED.format(d=sdir), sdir, exists=lambda p: False)
    assert rc == 127 and calls == []


def test_denial_does_not_echo_unbounded_argv(sdir):
    _, _, errs = run_serve("bash -c " + "x" * 5000, sdir)
    assert len(errs[0]) < 300


@pytest.mark.skipif(not os.path.exists("/usr/bin/rsync"), reason="no system rsync")
def test_real_rsync_client_against_serve(tmp_path):
    src = tmp_path / "state"
    (src / "inbox").mkdir(parents=True)
    (src / "pr").mkdir()
    (src / "pr" / "1.json").write_text("{}")
    (src / "inbox" / "secret.json").write_text("{}")
    (tmp_path / "outside.txt").write_text("nope")
    sdir = os.path.realpath(str(src))
    shim = tmp_path / "shim.py"
    shim.write_text(
        "#!%s\nimport os, sys\nsys.path.insert(0, %r)\nfrom claudekit.cli.queue import mirror\n"
        "args = sys.argv[1:]\nos.environ['SSH_ORIGINAL_COMMAND'] = ' '.join(args[1:])\n"
        "class A: dir = %r\nsys.exit(mirror.run_serve(A))\n"
        % (sys.executable, str(Path(mirror_src()).parent.parent.parent), sdir))
    shim.chmod(0o755)
    dest = tmp_path / "dest"
    dest.mkdir()
    proc = subprocess.run(
        ["/usr/bin/rsync", "-a", "--delete", "--exclude=/inbox/", "-e", str(shim),
         "host:%s/" % sdir, str(dest) + "/"], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert (dest / "pr" / "1.json").exists()
    assert not (dest / "inbox").exists()
    assert not (dest / "outside.txt").exists()


def mirror_src():
    import claudekit.cli.queue.mirror as m
    return m.__file__

