"""Safety net for docs readers mode: no test may read the vetted doc trees unlisted.

Scans every test and conftest file for the ways a test can touch ``docs/`` or ``.claude/plans/``
(literal paths, ``plan-*.md`` names, whole-tree ``.md`` walkers, ``git ls-files``/``git grep``),
generously: a file that merely mentions them counts. Each match must be in READER_TESTS (run in
readers mode) or in EXEMPT (audited as tmp-tree or string-only). A new reader fails here until
someone classifies it.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Set

from claudekit.queue.runner_docs_readers import READER_TESTS
from queue_flow.helpers.docs_readers_exempt import EXEMPT

ROOT = Path(__file__).resolve().parents[2]
SELF = {"test_docs_readers_guard.py", "test_docs_readers_match.py", "test_docs_readers_run.py",
        "docs_rig.py", "docs_readers_exempt.py"}
TOUCH = re.compile("|".join([
    r"\.claude/plans", r"""["']plans["']""", r"\bplans_dir\b", r"""["']docs["']""", r"\bdocs/""",
    r"plan-[\w*\-]+\.md", r"""rglob\(\s*["']\*\.md""", r"""glob\(\s*["']\*\*/\*\.md""",
    r"os\.walk\(", r"ls-files", r"""["']grep["']""", r"git grep"]))


def _reader_files() -> Set[str]:
    """READER_TESTS entries are files or file::test node ids; the guard works on files."""
    return {t.split("::")[0] for t in READER_TESTS}


def _files() -> List[Path]:
    found = [p for p in (ROOT / "tests").rglob("*.py") if p.name not in SELF]
    found += [p for p in ROOT.glob("conftest.py")]
    return sorted(found)


def _imports(text: str, stem: str) -> bool:
    return re.search(rf"(?:from|import)\s+[\w.]*\b{re.escape(stem)}\b", text) is not None


def referencing() -> Set[str]:
    """Repo-relative paths of test files that touch the vetted trees, directly or via a helper."""
    texts: Dict[Path, str] = {p: p.read_text(encoding="utf-8", errors="replace") for p in _files()}
    direct = {p for p, t in texts.items() if TOUCH.search(t)}
    helpers = [p.stem for p in direct if not p.name.startswith("test_")]
    via = {p for p, t in texts.items() if any(_imports(t, h) for h in helpers)}
    return {str(p.relative_to(ROOT)) for p in direct | via}


def test_every_referencing_test_is_classified():
    known = _reader_files() | set(EXEMPT)
    missing = sorted(referencing() - known)
    assert not missing, (
        "tests that touch docs/ or .claude/plans must be added to READER_TESTS "
        "(src/claudekit/queue/runner_docs_readers.py) or audited into EXEMPT: " + ", ".join(missing))


def test_classification_lists_are_clean():
    assert not _reader_files() & set(EXEMPT)
    gone = [t for t in (*_reader_files(), *EXEMPT) if not (ROOT / t).is_file()]
    assert not gone, f"listed test files do not exist: {gone}"


def test_reader_list_is_a_small_share_of_the_tests():
    total = len([p for p in (ROOT / "tests").rglob("test_*.py")])
    assert len(READER_TESTS) <= max(1, int(total * 0.15))


SWEEP_DIRS = ("scripts", ".claude/operations/scripts", "src")


def doc_touching_programs() -> List[Path]:
    """Scripts, installer and library modules (queue code excluded) that name the vetted trees."""
    progs = [p for d in SWEEP_DIRS for p in (ROOT / d).rglob("*")
             if p.suffix in (".py", ".sh") and "queue" not in p.parts and "__pycache__" not in p.parts]
    progs.append(ROOT / "install.sh")
    return [p for p in progs if TOUCH.search(p.read_text(encoding="utf-8", errors="replace"))]


def indirect() -> Set[str]:
    """Tests that name a doc-touching program: they may run it on the real tree in a subprocess."""
    names = {n for p in doc_touching_programs() for n in (p.name, p.stem, p.stem.replace("-", "_"))
             if len(n) > 8}
    found = set()
    for path in _files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(re.search(rf"\b{re.escape(n)}\b", text) for n in names):
            found.add(str(path.relative_to(ROOT)))
    return found


def test_tests_that_run_doc_touching_programs_are_classified():
    missing = sorted(indirect() - _reader_files() - set(EXEMPT))
    assert not missing, ("tests naming a script or module that reads docs/ or .claude/plans must be "
                         "in READER_TESTS or EXEMPT: " + ", ".join(missing))
