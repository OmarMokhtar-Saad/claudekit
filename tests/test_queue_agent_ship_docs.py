"""The agent merge rule in /ship and CLAUDE.md must match `ck ship`'s real refusals."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHIP_CMD = ROOT / ".claude" / "commands" / "ship.md"
CLAUDE_MD = ROOT / "CLAUDE.md"
SHIP_SRC = ROOT / "src" / "claudekit" / "queue" / "ship.py"

NOT_QUEUED = "repo not in the queue config"
NO_RECEIPT = "run `ck receipt` first"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_ship_command_routes_queued_repos_through_ck_ship():
    text = _text(SHIP_CMD)
    for needle in ("ck ship --dry-run", "ck receipt --scope affected", "ck queue status",
                   NOT_QUEUED, NO_RECEIPT, "never fall back to `gh pr create`"):
        assert needle in text, needle


def test_claude_md_states_the_merge_rule():
    text = _text(CLAUDE_MD)
    assert "ck ship --dry-run" in text
    assert NOT_QUEUED in text


def test_quoted_refusals_exist_in_ship_source():
    src = _text(SHIP_SRC)
    for refusal in (NOT_QUEUED, NO_RECEIPT):
        assert refusal in src, f"ship.py no longer says {refusal!r}; update /ship and CLAUDE.md"
