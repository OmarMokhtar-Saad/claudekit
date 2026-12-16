"""One helper for the validator gate tests: copy the validator module tree, mutate its text.

The validator is a handful of sibling modules; a mutant must be loaded with its siblings beside
it, so every test that mutates the validator goes through `mutated_validator`.
"""
from pathlib import Path
from typing import Callable, Dict

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR_DIR = REPO_ROOT / "src" / "claudekit" / "security"
_CANDIDATES = ["command_validator.py", "command_rules.py", "git_checks.py",
               "shell_parse.py", "heredoc.py", "heredoc_ask.py"]
VALIDATOR_MODULES = [name for name in _CANDIDATES if (VALIDATOR_DIR / name).exists()]
ENTRY = "command_validator.py"


def mutated_validator(tmp_path: Path, edit: Callable[[Dict[str, str]], None]) -> Path:
    """Copy the module tree to tmp_path/cv_tree, apply `edit` to the text map, return the entry."""
    files = {name: (VALIDATOR_DIR / name).read_text() for name in VALIDATOR_MODULES}
    edit(files)
    tree = tmp_path / "cv_tree"
    tree.mkdir(exist_ok=True)
    for name, text in files.items():
        (tree / name).write_text(text)
    return tree / ENTRY


def replace_once(files: Dict[str, str], old: str, new: str) -> None:
    """Replace `old` once; it must occur exactly once across all files."""
    hits = [name for name, text in files.items() if old in text]
    total = sum(files[name].count(old) for name in hits)
    assert total == 1, f"anchor {old!r} is not unique; update this test"
    files[hits[0]] = files[hits[0]].replace(old, new)


def replace_span(files: Dict[str, str], start_anchor: str, end_anchor: str, new: str) -> None:
    """Replace from `start_anchor` through the first `end_anchor` after it (inclusive)."""
    hits = [name for name, text in files.items() if start_anchor in text]
    assert len(hits) == 1, f"anchor {start_anchor!r} is not unique; update this test"
    text = files[hits[0]]
    start = text.index(start_anchor)
    end = text.index(end_anchor, start) + len(end_anchor)
    files[hits[0]] = text[:start] + new + text[end:]
