"""mirror key line rendering, the authorized_keys guard and ``ck queue mirror-key``."""
import os
import stat
from types import SimpleNamespace

import pytest

from claudekit.cli.queue import mirror
from claudekit.queue import mirror_serve as ms

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
CK = "/opt/pipx/bin/ck"
DIR = "/var/ck-queue/state"


def test_line_shape():
    line = ms.render_key_line(KEY + " me@host", CK, DIR)
    assert line.startswith('command="%s queue mirror-serve --dir %s",restrict ssh-ed25519 ' % (CK, DIR))
    assert line.endswith(" ck-queue-mirror") and "me@host" not in line


@pytest.mark.parametrize("pub,ck,d", [
    ('command="id" ' + KEY, CK, DIR), ("restrict " + KEY, CK, DIR), ("not a key", CK, DIR),
    ("", CK, DIR), (KEY, "ck", DIR), (KEY, CK, "rel/dir"), (KEY, CK, '/a"b'),
    (KEY, CK, "/a$(id)"), (KEY, CK, "/a;b"),
])
def test_line_refused(pub, ck, d):
    with pytest.raises(ValueError):
        ms.render_key_line(pub, ck, d)


def test_guard_flags_only_mirror_lines_without_command():
    good = ms.render_key_line(KEY, CK, DIR)
    text = "\n".join(["# c", "ssh-ed25519 AAAA other", good, "restrict " + KEY + " ck-queue-mirror",
                      'command="x" ' + KEY + " ck-queue-dispatcher"])
    assert ms.check_authorized_keys(text) == [4]
    assert ms.check_authorized_keys(good + "\n") == []


def args(tmp_path, **kw):
    pub = tmp_path / "k.pub"
    pub.write_text(kw.pop("pub", KEY + "\n"))
    return SimpleNamespace(pubkey=str(pub), ck=CK, dir=DIR, check=None, authorized_keys=None, **kw)


def test_cli_prints_line(tmp_path, capsys):
    assert mirror.run_key(args(tmp_path)) == 0
    assert capsys.readouterr().out.startswith('command="')


def test_cli_appends_once_with_mode_0600(tmp_path):
    ak = tmp_path / "ssh" / "authorized_keys"
    ak.parent.mkdir()
    ak.write_text("ssh-ed25519 AAAA other")
    a = args(tmp_path)
    a.authorized_keys = str(ak)
    assert mirror.run_key(a) == 0 and mirror.run_key(a) == 0
    text = ak.read_text()
    assert text.count("ck-queue-mirror") == 1 and text.startswith("ssh-ed25519 AAAA other\n")
    assert stat.S_IMODE(os.stat(ak).st_mode) == 0o600


def test_cli_refused_pubkey_exits_2_and_writes_nothing(tmp_path):
    ak = tmp_path / "authorized_keys"
    a = args(tmp_path, pub='command="id" ' + KEY)
    a.authorized_keys = str(ak)
    assert mirror.run_key(a) == 2 and not ak.exists()


def test_cli_check_mode(tmp_path, capsys):
    f = tmp_path / "ak"
    f.write_text("restrict " + KEY + " ck-queue-mirror\n")
    assert mirror.run_key(SimpleNamespace(check=str(f))) == 2
    assert ":1:" in capsys.readouterr().err
    f.write_text(ms.render_key_line(KEY, CK, DIR) + "\n")
    assert mirror.run_key(SimpleNamespace(check=str(f))) == 0
