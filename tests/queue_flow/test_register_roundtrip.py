"""Add then remove restores both files; the real registry row is wired in exactly one place."""
from __future__ import annotations

import json
import shutil

from tests.queue_flow.test_register_hooks import REPO, ROW, qrh, run

REGISTRY = REPO / ".claude" / "hooks" / "dispatch-registry.json"
PENDING = REPO / "tests" / "fixtures" / "owner_settings_pending.json"
SETTINGS = REPO / ".claude" / "settings.json"


def real_row() -> dict:
    rows = json.loads(REGISTRY.read_text(encoding="utf-8"))["events"]["SessionStart"]
    return next(r for r in rows if r["id"] == "queue-session")


def entry_places(row: dict, pending: dict, settings: dict) -> bool:
    """True when exactly one of the two places holds the exact entry."""
    entry = qrh.build_entry(row)
    in_pending = pending.get("SessionStart") == [entry]
    in_settings = settings["hooks"]["SessionStart"][-1:] == [entry]
    return in_pending != in_settings


def test_add_then_remove_restores_both_files(tmp_path):
    settings = tmp_path / "settings.json"
    shutil.copy(SETTINGS, settings)
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"events": {"SessionStart": [ROW]}}))
    pending = tmp_path / "pending.json"
    pending.write_text(qrh._dump({"SessionStart": [qrh.build_entry(ROW)]}))
    originals = (settings.read_bytes(), pending.read_bytes())
    assert run((settings, registry, pending)) == 0
    assert (settings.read_bytes(), pending.read_bytes()) != originals
    assert run((settings, registry, pending), "--remove") == 0
    assert (settings.read_bytes(), pending.read_bytes()) == originals


def test_real_row_is_in_exactly_one_place():
    pending = json.loads(PENDING.read_text(encoding="utf-8"))
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    assert entry_places(real_row(), pending, settings)


def test_the_comparison_can_fail():
    row = real_row()
    pending = {"SessionStart": [qrh.build_entry(row)]}
    pending["SessionStart"][0]["hooks"][0]["timeout"] = 99
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    assert not entry_places(row, pending, settings)
