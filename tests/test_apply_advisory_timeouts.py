"""Behavior of .claude/operations/scripts/apply_advisory_timeouts.py on temp copies."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".claude" / "operations" / "scripts" / "apply_advisory_timeouts.py"
REAL = ROOT / ".claude" / "settings.json"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=60)


def render(doc):
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def make_settings(tmp_path, mutate=None):
    """Copy of the real settings with timeouts and read-dedupe stripped (pre-apply state)."""
    doc = json.loads(REAL.read_text(encoding="utf-8"))
    for entry in doc["hooks"]["PostToolUse"]:
        for hook in entry["hooks"]:
            hook.pop("timeout", None)
    doc["hooks"]["PostToolUse"] = [
        e for e in doc["hooks"]["PostToolUse"]
        if "read-dedupe.py" not in json.dumps(e)]
    if mutate:
        mutate(doc)
    path = tmp_path / "settings.json"
    path.write_text(render(doc), encoding="utf-8")
    return path


def post(path):
    return json.loads(path.read_text(encoding="utf-8"))["hooks"]["PostToolUse"]


def test_first_run_applies_and_prints_diff(tmp_path):
    path = make_settings(tmp_path)
    before = len(post(path))
    res = run(str(path))
    assert res.returncode == 0
    assert res.stdout.strip() and "+" in res.stdout
    entries = post(path)
    assert len(entries) == before + 1
    assert all(5 <= h["timeout"] <= 10 for e in entries for h in e["hooks"])
    assert entries[-1]["matcher"] == "Read|Edit|Write|MultiEdit|NotebookEdit"
    assert "dispatch.sh" not in entries[-1]["hooks"][0]["command"]


def test_second_run_is_idempotent(tmp_path):
    path = make_settings(tmp_path)
    run(str(path))
    once = path.read_bytes()
    res = run(str(path))
    assert res.returncode == 0 and "already applied" in res.stdout
    assert path.read_bytes() == once


def test_valid_timeout_kept_and_out_of_range_replaced(tmp_path):
    def mutate(doc):
        entries = doc["hooks"]["PostToolUse"]
        entries[0]["hooks"][0]["timeout"] = 7
        entries[1]["hooks"][0]["timeout"] = 60
    path = make_settings(tmp_path, mutate)
    assert run(str(path)).returncode == 0
    entries = post(path)
    assert entries[0]["hooks"][0]["timeout"] == 7
    assert entries[1]["hooks"][0]["timeout"] == 10


def test_unstable_round_trip_refused_untouched(tmp_path):
    path = make_settings(tmp_path)
    path.write_text(path.read_text(encoding="utf-8").replace("  ", "    ", 1),
                    encoding="utf-8")
    before = path.read_bytes()
    res = run(str(path))
    assert res.returncode == 3
    assert path.read_bytes() == before


def test_invalid_json_refused_untouched(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    assert run(str(path)).returncode == 3
    assert path.read_text(encoding="utf-8") == "{not json"


def test_check_mode_never_writes(tmp_path):
    path = make_settings(tmp_path)
    before = path.read_bytes()
    res = run("--check", str(path))
    assert res.returncode == 1 and res.stdout.strip()
    assert path.read_bytes() == before
    run(str(path))
    assert run("--check", str(path)).returncode == 0


def test_other_events_untouched(tmp_path):
    path = make_settings(tmp_path)
    before = json.loads(path.read_text(encoding="utf-8"))
    run(str(path))
    after = json.loads(path.read_text(encoding="utf-8"))
    for key in before:
        if key != "hooks":
            assert after[key] == before[key]
    for event, value in before["hooks"].items():
        if event != "PostToolUse":
            assert after["hooks"][event] == value
