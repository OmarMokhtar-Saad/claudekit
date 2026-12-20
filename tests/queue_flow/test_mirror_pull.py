"""mirror-pull: argv shape and the --delete dest guard."""
import os
from types import SimpleNamespace

import pytest

from claudekit.cli.queue import mirror
from claudekit.queue import mirror_pull as mp

HOME = "/Users/someone"


def argv(**kw):
    base = dict(host="air.example", user=None, key="/keys/k", src="/srv/state", dest="/mirror/d")
    base.update(kw)
    return mp.build_argv(base["host"], base["user"], base["key"], base["src"], base["dest"])


def test_argv_shape():
    a = argv(user="q")
    assert isinstance(a, list) and a[0] == "/usr/bin/rsync"
    assert "--delete" in a and "--exclude=/.ck-queue-mirror" in a and "--exclude=/inbox/" in a
    ssh = a[a.index("-e") + 1]
    assert "StrictHostKeyChecking=yes" in ssh and "-i /keys/k" in ssh and "BatchMode=yes" in ssh
    assert a[-2:] == ["q@air.example:/srv/state/", "/mirror/d/"]


@pytest.mark.parametrize("kw", [
    {"host": "-oProxyCommand=x"}, {"host": "a b"}, {"user": "-oProxyCommand=x"}, {"host": ""},
    {"key": "rel"}, {"key": "/k/../x"}, {"src": "rel"}, {"src": "/a b"}, {"dest": "rel"},
    {"dest": "/a/../b"}, {"src": "/a;id"},
])
def test_argv_refused(kw):
    with pytest.raises(mp.PullError):
        argv(**kw)


@pytest.mark.parametrize("dest", ["/", HOME, "/Users", "rel", "/a/../b"])
def test_dest_refused(dest):
    with pytest.raises(mp.PullError):
        mp.check_dest(dest, HOME, True, False)


def test_nonempty_without_marker_refused_with_marker_ok():
    with pytest.raises(mp.PullError):
        mp.check_dest("/m/d", HOME, False, False)
    mp.check_dest("/m/d", HOME, False, True)


def test_prepare_marks_missing_and_empty_dest(tmp_path):
    home = str(tmp_path / "home")
    fresh = tmp_path / "new" / "d"
    mp.prepare_dest(str(fresh), home)
    assert (fresh / mp.MARKER).exists()
    empty = tmp_path / "empty"
    empty.mkdir()
    mp.prepare_dest(str(empty), home)
    assert (empty / mp.MARKER).exists()


def test_prepare_refuses_unrelated_dir_and_keeps_it(tmp_path):
    victim = tmp_path / "docs"
    victim.mkdir()
    (victim / "a.txt").write_text("x")
    with pytest.raises(mp.PullError):
        mp.prepare_dest(str(victim), str(tmp_path / "home"))
    assert os.listdir(victim) == ["a.txt"]


def test_cli_refuses_with_exit_2_without_running(tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(mirror.subprocess, "run", lambda *a, **k: called.append(a))
    monkeypatch.setenv("HOME", str(tmp_path))
    a = SimpleNamespace(host="h.example", user=None, key="/k", src="/s", dest=str(tmp_path))
    assert mirror.run_pull(a) == 2 and called == []
