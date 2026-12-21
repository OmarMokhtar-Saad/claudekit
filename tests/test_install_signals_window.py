"""QUIT/HUP handling in the two spots the plain signal tests cannot reach: inside the swap
window (install.sh ignores INT/TERM/QUIT/HUP there) and after success (the lock must still be
released). Delivery is deterministic: a quiet shim or a BASH_ENV `echo` writes a marker first.
"""
import signal

import pytest
from test_install_signals import BASH, _first_install, _signalled_install

pytestmark = [pytest.mark.serial, pytest.mark.skipif(BASH is None, reason="bash required")]

SIGNALS = [
    pytest.param(signal.SIGQUIT, 131, id="QUIT"),
    pytest.param(signal.SIGHUP, 129, id="HUP"),
]


def _staging_free(target):
    assert not (target / ".claude.install.lock").exists()
    assert not list(target.glob(".claude.staging.*"))


@pytest.mark.parametrize("sig,_code", SIGNALS)
def test_signal_inside_swap_window_is_ignored(tmp_path, sig, _code):
    """Old behaviour with the window trap list not extended: the QUIT/HUP trap fires inside
    the window, staging is deleted after .claude moved to .bak, rc 131/129, no live .claude."""
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    # `mv "$FINAL_DEST" "$BACKUP"` is the first call carrying ".claude.bak-"
    rc, out, _listing, _tmpdir = _signalled_install(
        tmp_path, target, "mv", ".claude.bak-", sig, quiet=True)
    assert rc == 0, (rc, out)
    assert "Installation failed" not in out
    assert (target / ".claude" / "agents").is_dir()
    assert len(list(target.glob(".claude.bak-*"))) == 1
    _staging_free(target)


def _echo_hook(tmp_path):
    """BASH_ENV file: `echo` blocks (after writing the marker) on the final banner line.

    The block is a loop of short sleeps, not one `sleep 30`: a HUP that lands in a child
    between fork and exec can be lost there, and bash then waits for the whole sleep before
    its own trap runs. With 0.1 s sleeps bash runs its trap within one step (load-safe)."""
    marker = tmp_path / "marker"
    hook = tmp_path / "echo_hook.sh"
    hook.write_text(
        "echo() {\n"
        '  case "$*" in\n'
        '    *"Start using ClaudeKit"*) /bin/ls -1 "$TMPDIR" > "%s.tmp" && /bin/mv "%s.tmp" "%s"\n'
        "      i=0; while [ $i -lt 300 ]; do sleep 0.1; i=$((i+1)); done ;;\n"
        "  esac\n"
        '  builtin echo "$@"\n'
        "}\n" % (marker, marker, marker)
    )
    return hook


@pytest.mark.parametrize("sig,code", SIGNALS)
def test_signal_after_success_releases_lock(tmp_path, sig, code):
    """Old behaviour: bash skips the EXIT trap on an untrapped SIGQUIT (rc -3), leaking the
    lock; after `trap - ERR INT TERM` a HUP must not print the post-swap interrupt text."""
    target = tmp_path / "proj"
    target.mkdir()
    _first_install(tmp_path, target)
    rc, out, _listing, _tmpdir = _signalled_install(
        tmp_path, target, None, None, sig, bash_env=_echo_hook(tmp_path))
    if sig == signal.SIGHUP:
        # bash re-raises the signal when it dies of the default action
        assert rc in (code, -signal.SIGHUP), (rc, out)
        assert "Interrupted after the swap" not in out
    else:
        assert rc == code, (rc, out)
    assert (target / ".claude" / "agents").is_dir()
    _staging_free(target)
