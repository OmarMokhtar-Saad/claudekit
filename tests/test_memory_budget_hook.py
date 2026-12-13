"""Behavioural tests for the memory-budget hook (.claude/hooks/memory-budget.py).

Each test drives the real script as a subprocess. The mutation that turns it red is named
in its docstring.
"""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".claude" / "hooks" / "memory-budget.py"


def run(args=(), payload=None, state=None, **env):
    environ = {k: v for k, v in os.environ.items() if not k.startswith("CK_MEMORY")}
    environ["ECC_HOOK_PROFILE"] = "standard"
    if state is not None:
        environ["CK_MEMORY_STATE_DIR"] = str(state)
    environ.update({k: str(v) for k, v in env.items()})
    stdin = payload if isinstance(payload, str) else json.dumps(payload or {})
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin, capture_output=True, text=True, env=environ, timeout=30,
    )


def index(tmp_path, lines, width=10):
    mem = tmp_path / "memory"
    mem.mkdir(exist_ok=True)
    (mem / "MEMORY.md").write_text("".join("x" * (width - 1) + "\n" for _ in range(lines)))
    return mem


def start(mem, state, session="s1"):
    p = {"hook_event_name": "SessionStart", "session_id": session}
    return run(["--event", "SessionStart"], p, state, CK_MEMORY_DIR=mem)


def stop(mem, state, session="s1"):
    p = {"hook_event_name": "Stop", "session_id": session}
    return run(["--event", "Stop"], p, state, CK_MEMORY_DIR=mem)


def ctx(proc):
    assert proc.returncode == 0
    if not proc.stdout.strip():
        return None
    return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]


def test_over_by_lines_names_hidden_and_doc(tmp_path):
    """Mutation: change INDEX_CUT_LINES => the 20 hidden / over wording goes red."""
    text = ctx(start(index(tmp_path, 220, 123), tmp_path / "st"))
    assert "220 lines" in text and "20 lines are NOT loaded" in text
    assert "Keeping MEMORY.md under the cut" in text


def test_over_by_bytes_only(tmp_path):
    """Mutation: drop the bytes clause in level() => silent/warn instead of over."""
    text = ctx(start(index(tmp_path, 120, 220), tmp_path / "st"))
    assert "are NOT loaded" in text


def test_under_warn_is_silent(tmp_path):
    assert ctx(start(index(tmp_path, 150), tmp_path / "st")) is None


def test_warn_says_not_truncated(tmp_path):
    """Mutation: WARN_PCT default 80 -> 100 => silent at 170 lines."""
    assert "Not yet truncated" in ctx(start(index(tmp_path, 170), tmp_path / "st"))


def test_dir_via_transcript_sibling(tmp_path):
    index(tmp_path, 220)
    p = {"hook_event_name": "SessionStart", "session_id": "s",
         "transcript_path": str(tmp_path / "t.jsonl")}
    assert "NOT loaded" in ctx(run(["--event", "SessionStart"], p, tmp_path / "st"))


def test_no_dir_is_silent(tmp_path):
    proc = run(["--event", "SessionStart"], {"session_id": "s"}, tmp_path / "st")
    assert proc.returncode == 0 and not proc.stdout.strip()


def test_stop_nudges_only_on_growth(tmp_path):
    """Mutation: nudge unconditionally => the unchanged case goes red."""
    st = tmp_path / "st"
    mem = index(tmp_path, 170)
    start(mem, st)
    assert not stop(mem, st).stdout.strip()
    index(tmp_path, 175)
    body = json.loads(stop(mem, st).stdout)
    assert "175 lines" in body["systemMessage"]


def test_stop_without_snapshot_is_silent(tmp_path):
    assert not stop(index(tmp_path, 220), tmp_path / "st").stdout.strip()


def test_fail_open(tmp_path):
    st = tmp_path / "st"
    for args, payload in ((["--event", "Stop"], "{not json"), (["--event", "Bogus"], {}),
                          ([], "[1,2]")):
        proc = run(args, payload, st, CK_MEMORY_DIR=tmp_path)
        assert proc.returncode == 0 and not proc.stdout.strip()
    mem = index(tmp_path, 220)
    (mem / "MEMORY.md").chmod(0)
    try:
        assert start(mem, st).returncode == 0
    finally:
        (mem / "MEMORY.md").chmod(0o644)


def test_off_switch(tmp_path):
    mem = index(tmp_path, 220)
    p = {"hook_event_name": "SessionStart", "session_id": "s"}
    proc = run(["--event", "SessionStart"], p, tmp_path / "st", CK_MEMORY_DIR=mem,
               CK_MEMORY_BUDGET="off")
    assert proc.returncode == 0 and not proc.stdout.strip()


def test_state_only_under_state_dir_mode_0700(tmp_path):
    """Mutation: makedirs without mode=0o700 / chmod => mode assertion red."""
    st = tmp_path / "st"
    mem = index(tmp_path, 220)
    before = {p.name for p in tmp_path.iterdir()}
    start(mem, st)
    assert (st / "state.json").is_file()
    assert stat.S_IMODE(st.stat().st_mode) == 0o700
    assert {p.name for p in tmp_path.iterdir()} == before | {"st"}


def test_malformed_state_ignored(tmp_path):
    """Mutation: trust state.json blindly => Stop crashes or nudges on garbage."""
    st = tmp_path / "st"
    st.mkdir()
    mem = index(tmp_path, 220)
    for junk in ("{broken", "[]", '{"s1": "oops"}'):
        (st / "state.json").write_text(junk)
        assert not stop(mem, st).stdout.strip()
    (st / "state.json").write_text("{broken")
    assert start(mem, st).returncode == 0
    assert json.loads((st / "state.json").read_text())["s1"] == [220, 2200]


def test_probe_found_and_not_found(tmp_path):
    """Mutation: probe exits 0 on not-found => exit-code assertion red."""
    mem = index(tmp_path, 170)
    ok = run(["--probe", "--memory-dir", str(mem)])
    assert ok.returncode == 0
    assert f"dir={mem} source=flag lines=170 bytes=1700 level=warn" in ok.stdout
    bad = run(["--probe", "--memory-dir", str(tmp_path / "nope")])
    assert bad.returncode == 3 and "dir=NOT FOUND" in bad.stdout
    hook = run(["--event", "SessionStart"], {"session_id": "s"}, tmp_path / "st",
               CK_MEMORY_DIR=tmp_path / "nope")
    assert hook.returncode == 0 and not hook.stdout.strip()
    js = json.loads(run(["--probe", "--json", "--memory-dir", str(mem)]).stdout)
    assert (js["lines"], js["bytes"], js["level"], js["source"]) == (170, 1700, "warn", "flag")


def test_registry_rows():
    reg = json.loads((REPO / ".claude/hooks/dispatch-registry.json").read_text())
    for event in ("SessionStart", "Stop"):
        rows = [r for r in reg["events"][event] if r["id"] == "memory-budget"]
        assert len(rows) == 1
        assert rows[0]["tier"] == "advisory" and rows[0]["args"] == ["--event", event]
