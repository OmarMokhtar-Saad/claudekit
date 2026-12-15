"""fleet_sync_config.load_private_stacks: a bad fleet-private.json is ignored, never fatal."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / ".claude" / "operations" / "scripts"


def _load():
    spec = importlib.util.spec_from_file_location("fleet_sync_config_t", SCRIPTS / "fleet_sync_config.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cfg = _load()


def _load_private(tmp_path, text):
    path = tmp_path / "fleet-private.json"
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return cfg.load_private_stacks(str(path))


def test_missing_file_is_empty(tmp_path):
    assert cfg.load_private_stacks(str(tmp_path / "none.json")) == ({}, [])


def test_malformed_json_is_ignored_with_warning(tmp_path):
    """Old: `{bad` raised JSONDecodeError at import."""
    stacks, warnings = _load_private(tmp_path, "{bad")
    assert stacks == {} and len(warnings) == 1


def test_non_utf8_is_ignored_with_warning(tmp_path):
    stacks, warnings = _load_private(tmp_path, b'{"r": ["python"]}\xff')
    assert stacks == {} and warnings


def test_top_level_list_is_ignored(tmp_path):
    """Old: `["x"]` made STACKS.update raise ValueError at import."""
    stacks, warnings = _load_private(tmp_path, '["x"]')
    assert stacks == {} and warnings


def test_string_value_is_dropped(tmp_path):
    """Old: {"r": "python"} was kept and iterated per character, later KeyError: 'p'."""
    stacks, warnings = _load_private(tmp_path, '{"r": "python"}')
    assert stacks == {} and warnings


def test_unknown_stack_is_dropped(tmp_path):
    stacks, warnings = _load_private(tmp_path, '{"r": ["go"], "ok": ["python"]}')
    assert stacks == {"ok": ["python"]} and len(warnings) == 1


def test_traversal_name_is_dropped(tmp_path):
    text = json.dumps({"..": ["python"], "a/b": ["python"], "": ["python"], "ok": ["java"]})
    stacks, warnings = _load_private(tmp_path, text)
    assert stacks == {"ok": ["java"]} and len(warnings) == 3


def test_valid_entry_kept(tmp_path):
    stacks, warnings = _load_private(tmp_path, '{"work": ["java", "python"]}')
    assert stacks == {"work": ["java", "python"]} and warnings == []


def test_import_with_bad_private_file_does_not_crash(tmp_path):
    """Old: `{bad` raised JSONDecodeError at import, rc 1."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "fleet-private.json").write_text("{bad")
    code = ("import sys; sys.path.insert(0, %r); import fleet_sync_config as c; "
            "assert c.PRIVATE_STACKS == {}" % str(SCRIPTS))
    proc = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          env={"PATH": os.environ.get("PATH", ""), "HOME": str(home)})
    assert proc.returncode == 0, proc.stderr
    assert "fleet-sync: ignoring fleet-private.json" in proc.stderr
