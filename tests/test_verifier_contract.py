"""H5: verifier.md requires an end-to-end artifact line and a bounded log tail."""
from __future__ import annotations

from pathlib import Path

VERIFIER = Path(__file__).resolve().parent.parent / ".claude" / "agents" / "verifier.md"


def _text():
    return VERIFIER.read_text(encoding="utf-8")


def test_verifier_requires_e2e_artifact_line():
    text = _text()
    assert "Artifact:" in text
    assert ".claude/runtime/" in text


def test_verifier_log_tail_rule():
    assert "tail -n 80" in _text()
