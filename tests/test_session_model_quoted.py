"""session-model.py reads argv exactly (KERN_PROCARGS2 on macOS), not by splitting ps text."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "session-model.py"
SLEEP = [sys.executable, "-c", "import time; time.sleep(30)"]


def _hook():
    spec = importlib.util.spec_from_file_location("session_model_quoted", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _buffer(argc, *argv):
    head = argc.to_bytes(4, sys.byteorder) + b"/bin/claude\0\0\0"
    return head + b"".join(a.encode() + b"\0" for a in argv) + b"HOME=/x\0"


def test_parse_procargs2_synthetic_buffer():
    hook = _hook()
    assert hook._parse_procargs2(_buffer(3, "claude", "--model", "opus")) == [
        "claude", "--model", "opus"]
    assert hook._parse_procargs2(_buffer(1, "--model injected-x")) == ["--model injected-x"]
    assert hook._parse_procargs2(b"\x01") == []
    assert hook._parse_procargs2(b"") == []


def test_procargs2_precedes_ps_and_proc_wins(monkeypatch):
    hook = _hook()

    def boom(pid):
        raise AssertionError("must not be called")
    monkeypatch.setattr(hook, "_args_from_proc", lambda pid: [])
    monkeypatch.setattr(hook, "_args_from_procargs2", lambda pid: ["claude", "--model", "m1"])
    monkeypatch.setattr(hook, "_args_from_ps", boom)
    assert hook._from_argv("123") == "m1"
    monkeypatch.setattr(hook, "_args_from_proc", lambda pid: ["x", "--model", "m0"])
    monkeypatch.setattr(hook, "_args_from_procargs2", boom)
    assert hook._from_argv("123") == "m0"


@pytest.mark.skipif(sys.platform != "darwin", reason="red only on macOS before the fix")
def test_quoted_model_text_is_not_a_flag():
    """One argv element "--model injected-x" is not a flag (on Linux /proc is already exact)."""
    proc = subprocess.Popen(SLEEP + ["--model injected-x"])
    try:
        assert _hook()._from_argv(proc.pid) is None
    finally:
        proc.kill()


@pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="needs argv access")
def test_separate_model_args_are_read():
    proc = subprocess.Popen(SLEEP + ["--model", "real-x"])
    try:
        assert _hook()._from_argv(proc.pid) == "real-x"
    finally:
        proc.kill()
