"""Source-file text assertions that stale path/location claims stay fixed (plan C2)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_output_filter_docstring_current():
    text = (ROOT / ".claude" / "hooks" / "output_filter.py").read_text(encoding="utf-8")
    assert "lives in .claude/hooks" in text
    assert "WHY IT LIVES HERE AND NOT IN .claude/hooks/" not in text


def test_output_filters_readme_path():
    data = json.loads((ROOT / ".claude" / "hooks" / "output-filters.json").read_text(encoding="utf-8"))
    readme = "\n".join(data["_README"])
    assert ".claude/hooks/output_filter.py" in readme
    assert "operations/scripts/output_filter" not in readme


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_research_md_mentions_replay_exists():
    text = _read(".ai/RESEARCH.md")
    assert "eventlog.replay" in text
    assert "the replay engine does not" not in text


def test_hook_docs_have_rows_for_new_hooks():
    for rel in (".ai/HOOKS.md", "docs/HOOKS.md", ".claude/hooks/README.md"):
        text = _read(rel)
        for hook in ("post-edit-diagnostics.py", "loop-detect.py", "brief-contract-gate.py"):
            assert hook in text, (rel, hook)


def test_hook_docs_have_no_stale_output_filter_path():
    for rel in (".ai/HOOKS.md", "docs/HOOKS.md"):
        assert "operations/scripts/output_filter" not in _read(rel), rel
