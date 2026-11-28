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
