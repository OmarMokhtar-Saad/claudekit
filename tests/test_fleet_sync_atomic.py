"""fleet-sync integration: settings.json writes are crash-safe and serialised.

The concurrency test proves fleet-sync serialises with ITSELF (and any writer using
atomic_io) only; the real `install_overrides.py settings` takes no lock, so closing that
gap is an owner-gated follow-up, not covered here.
"""
from __future__ import annotations

import importlib.util
import json
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".claude" / "operations" / "scripts"
SCRIPT = SCRIPTS / "fleet-sync.py"
WINDOW = 175000

PRELUDE = (
    "import sys, os, json, time, signal, importlib.util\n"
    f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
    f"spec = importlib.util.spec_from_file_location('fs', {str(SCRIPT)!r})\n"
    "fs = importlib.util.module_from_spec(spec); sys.modules['fs'] = fs\n"
    "spec.loader.exec_module(fs)\n"
    "import atomic_io\n"
)


def load():
    spec = importlib.util.spec_from_file_location("fleet_sync_atomic_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


fs = load()


def project(tmp_path, text):
    (tmp_path / ".claude").mkdir(parents=True, exist_ok=True)
    p = tmp_path / ".claude" / "settings.json"
    p.write_text(text, encoding="utf-8")
    return str(tmp_path), p


def spawn(code, *args):
    return subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + code, *args],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


BEFORE = '{\n  "permissions": {},\n  "hooks": {}\n}\n'


def test_carry_autocompact_never_leaves_half_written_settings(tmp_path):
    proj, settings = project(tmp_path, BEFORE)
    code = ("atomic_io.os.replace = lambda *a: os.kill(os.getpid(), signal.SIGKILL)\n"
            f"fs.carry_autocompact_window(sys.argv[1], {WINDOW}, False)\n")
    p = spawn(code, proj)
    p.communicate(timeout=60)
    assert p.returncode == -signal.SIGKILL
    assert settings.read_text(encoding="utf-8") == BEFORE
    json.loads(settings.read_text(encoding="utf-8"))


WORKER = (
    "proj, i = sys.argv[1], int(sys.argv[2])\n"
    "go = os.path.join(proj, 'go')\n"
    "while not os.path.exists(go): time.sleep(0.01)\n"
    "path = os.path.join(proj, '.claude', 'settings.json')\n"
    "if i % 2 == 0:\n"
    f"    fs.carry_autocompact_window(proj, {WINDOW}, False)\n"
    "else:\n"
    "    def fn(t):\n"
    "        d = json.loads(t); time.sleep(0.05); d['extra%d' % i] = i\n"
    "        return json.dumps(d, indent=2) + '\\n'\n"
    "    atomic_io.locked_update(path, fn, timeout=60)\n"
)


def test_concurrent_settings_merge_keeps_every_key(tmp_path):
    for n in range(3):
        proj, settings = project(tmp_path / f"r{n}", BEFORE)
        procs = [spawn(WORKER, proj, str(i)) for i in range(6)]
        time.sleep(0.5)
        (Path(proj) / "go").write_text("go")
        for p in procs:
            out, err = p.communicate(timeout=60)
            assert p.returncode == 0, err
        data = json.loads(settings.read_text(encoding="utf-8"))
        assert data[fs.AUTOCOMPACT_KEY] == WINDOW
        assert all(f"extra{i}" in data for i in (1, 3, 5))


def test_dry_run_takes_no_lock_and_writes_nothing(tmp_path, monkeypatch):
    proj, settings = project(tmp_path, BEFORE)
    monkeypatch.setattr(fs, "LOCK_TIMEOUT", 0.2)
    with fs.atomic_io.file_lock(str(settings)):
        status, msg = fs.carry_autocompact_window(proj, WINDOW, True)
        assert status == "edited"
        assert settings.read_text(encoding="utf-8") == BEFORE
        status, msg = fs.carry_autocompact_window(proj, WINDOW, False)
        assert status == "skipped" and "lock busy" in msg
    assert settings.read_text(encoding="utf-8") == BEFORE


def test_foreign_symlink_lock_is_skipped_not_raised(tmp_path, monkeypatch):
    proj, settings = project(tmp_path, BEFORE)
    victim = tmp_path / "victim"
    victim.write_text("keep", encoding="utf-8")
    lock = Path(fs.atomic_io._lock_path(str(settings)))
    lock.symlink_to(victim)
    try:
        status, msg = fs.carry_autocompact_window(proj, WINDOW, False)
    finally:
        lock.unlink()
    assert status == "skipped"
    assert "lock busy" not in msg and "left alone" in msg
    assert victim.read_text(encoding="utf-8") == "keep"
    assert settings.read_text(encoding="utf-8") == BEFORE


def test_failed_replace_leaves_settings_untouched(tmp_path, monkeypatch):
    proj, settings = project(tmp_path, BEFORE)

    def boom(*_a):
        raise OSError("replace refused")

    monkeypatch.setattr(fs.atomic_io.os, "replace", boom)
    status, msg = fs.carry_autocompact_window(proj, WINDOW, False)
    assert status == "skipped"
    assert "lock busy" not in msg and "left alone" in msg
    assert settings.read_text(encoding="utf-8") == BEFORE
    assert [p for p in settings.parent.iterdir() if p.name.endswith(".tmp")] == []


def test_no_bare_write_opens_remain():
    src = SCRIPT.read_text(encoding="utf-8")
    assert re.search(r"""open\([^)]*["']w["']""", src) is None
