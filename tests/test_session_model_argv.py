"""session-model.py reads the claude argv from /proc first, then `ps -ww` (deterministic paths)."""
import importlib.util
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "session-model.py"


def _hook():
    spec = importlib.util.spec_from_file_location("session_model", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_proc_cmdline_wins_and_ps_is_not_called(monkeypatch):
    hook = _hook()
    monkeypatch.setattr(hook, "_args_from_proc", lambda pid: ["claude", "--model", "fable"])

    def boom(pid):
        raise AssertionError("ps must not run when /proc answered")
    monkeypatch.setattr(hook, "_args_from_ps", boom)
    assert hook._from_argv("123") == "fable"


def test_ps_is_the_fallback_when_proc_is_empty(monkeypatch):
    hook = _hook()
    monkeypatch.setattr(hook, "_args_from_proc", lambda pid: [])
    # KERN_PROCARGS2 (macOS) sits between /proc and ps; empty it too, else on macOS it
    # reads the real pid 123 and ps is never reached.
    monkeypatch.setattr(hook, "_args_from_procargs2", lambda pid: [])
    monkeypatch.setattr(hook, "_args_from_ps", lambda pid: ["claude", "--model=opus"])
    assert hook._from_argv("123") == "opus"


def test_ps_is_called_with_ww(monkeypatch):
    hook = _hook()
    seen = {}

    class Done:
        stdout = "claude --model sonnet"

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return Done()
    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    assert hook._args_from_ps(5) == ["claude", "--model", "sonnet"]
    assert "-ww" in seen["cmd"]


def test_proc_cmdline_parses_nul_separated_argv(tmp_path, monkeypatch):
    hook = _hook()
    real_open = open
    f = tmp_path / "cmdline"
    f.write_bytes(b"claude\0--model\0fable\0")

    def fake_open(p, *a, **k):
        return real_open(f if str(p).startswith("/proc/") else p, *a, **k)
    monkeypatch.setattr("builtins.open", fake_open)
    assert hook._args_from_proc("9") == ["claude", "--model", "fable"]
