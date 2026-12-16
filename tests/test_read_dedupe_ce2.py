"""ce2-hooks: read-dedupe session-id collisions, pruning and on-disk change reset."""

import json
import os
import time

from read_dedupe_helpers import hint_of, read, run_hook, state_json

DAY = 86400


def _state_dir(tmp_path):
    return tmp_path / ".claude" / "hooks" / ".state"


def _names(tmp_path):
    return sorted(p.name for p in _state_dir(tmp_path).glob("read-dedupe-*.json"))


def _age(path, days):
    stamp = time.time() - days * DAY
    os.utime(path, (stamp, stamp))


def test_session_ids_differing_only_in_punctuation_do_not_share_state(tmp_path):
    """Old: `a/b`, `a b` and `ab` all wrote read-dedupe-ab.json."""
    for sid in ("a/b", "a b", "ab"):
        assert run_hook(tmp_path, *read("/x/f.py"), session=sid).returncode == 0
    assert len(_names(tmp_path)) == 3


def test_long_ids_with_same_first_64_chars_do_not_collide(tmp_path):
    """Old: both ids were cut to the same 64 characters."""
    for tail in ("1", "2"):
        run_hook(tmp_path, *read("/x/f.py"), session="z" * 64 + tail)
    assert len(_names(tmp_path)) == 2


def test_plain_session_id_keeps_its_file_name(tmp_path):
    run_hook(tmp_path, *read("/x/f.py"), session="s1")
    assert _names(tmp_path) == ["read-dedupe-s1.json"]


def test_old_state_files_are_pruned_on_a_new_session(tmp_path):
    """Old: nothing was ever deleted."""
    sd = _state_dir(tmp_path)
    sd.mkdir(parents=True)
    for name, days in (("read-dedupe-old.json", 15), ("read-dedupe-old.json.9.tmp", 15),
                       ("read-dedupe-recent.json", 1), ("other-hook-old.json", 15)):
        (sd / name).write_text("{}", encoding="utf-8")
        _age(sd / name, days)
    run_hook(tmp_path, *read("/x/f.py"), session="fresh")
    left = sorted(p.name for p in sd.iterdir())
    assert left == ["other-hook-old.json", "read-dedupe-fresh.json", "read-dedupe-recent.json"]


def test_prune_runs_only_on_first_call_of_a_session(tmp_path):
    run_hook(tmp_path, *read("/x/f.py"), session="s1")
    late = _state_dir(tmp_path) / "read-dedupe-late.json"
    late.write_text("{}", encoding="utf-8")
    _age(late, 20)
    run_hook(tmp_path, *read("/x/f.py"), session="s1")
    assert late.exists()


def test_bash_edited_file_resets_the_repeat_count(tmp_path):
    """Old: no reset; the 6th read said 'read 6 times' and the state held 6 rows."""
    target = tmp_path / "f.py"
    target.write_text("a\n", encoding="utf-8")
    call = read(str(target))
    out = [hint_of(run_hook(tmp_path, *call)) for _ in range(3)]
    assert out[:2] == ["", ""] and "read 3 times" in out[2]
    target.write_text("a much longer body\n", encoding="utf-8")  # stands in for sed -i
    out = [hint_of(run_hook(tmp_path, *call)) for _ in range(2)]
    assert out == ["", ""]
    entry = state_json(tmp_path)["paths"][os.path.normpath(str(target))]
    assert entry["reads"] == 2 and len(entry["rows"]) == 2
    assert "read 3 times" in hint_of(run_hook(tmp_path, *call))


def test_unchanged_file_still_hints(tmp_path):
    target = tmp_path / "f.py"
    target.write_text("a\n", encoding="utf-8")
    out = [hint_of(run_hook(tmp_path, *read(str(target)))) for _ in range(3)]
    assert out[:2] == ["", ""] and "read 3 times" in out[2]


def test_state_without_signature_loads(tmp_path):
    target = tmp_path / "f.py"
    target.write_text("a\n", encoding="utf-8")
    key = os.path.normpath(str(target))
    sd = _state_dir(tmp_path)
    sd.mkdir(parents=True)
    rows = [{"start": 1, "end": 2000}]
    (sd / "read-dedupe-s1.json").write_text(
        json.dumps({"paths": {key: {"reads": 1, "q": 0, "rows": rows}}}), encoding="utf-8")
    result = run_hook(tmp_path, *read(str(target)))
    assert result.returncode == 0 and result.stderr == ""
    entry = state_json(tmp_path)["paths"][key]
    assert entry["reads"] == 2 and entry["sig"]


def test_missing_file_never_clears(tmp_path):
    """A stat error must keep the rows: read a real file, delete it, read again."""
    target = tmp_path / "f.py"
    target.write_text("a\n", encoding="utf-8")
    call = read(str(target))
    run_hook(tmp_path, *call)
    run_hook(tmp_path, *call)
    target.unlink()
    result = run_hook(tmp_path, *call)
    assert result.returncode == 0 and result.stderr == ""
    entry = state_json(tmp_path)["paths"][os.path.normpath(str(target))]
    assert entry["reads"] == 3 and len(entry["rows"]) == 3
