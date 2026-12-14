"""Helpers for the changelog-file tests: load the hyphenated script, build a tree, run a mode."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build-changelog.py"

BASE = (
    "# Changelog\n\n## [Unreleased]\n\n### Fixed\n- Fixed: old one\n\n"
    "### Added\n- Added: old two\n\n## [1.0.0] - 2026-01-01\n\n### Fixed\n- Fixed: ancient\n"
)


def load_script():
    spec = importlib.util.spec_from_file_location("build_changelog", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_tree(tmp_path, changelog=BASE, **fragments):
    """Write CHANGELOG.md and changelog.d/<name>.md (name `a_b` becomes `a-b.md`); return the root."""
    folder = tmp_path / "changelog.d"
    folder.mkdir()
    (folder / "README.md").write_text("# readme\n", encoding="utf-8")
    if changelog is not None:
        (tmp_path / "CHANGELOG.md").write_bytes(changelog.encode("utf-8"))
    for name, text in fragments.items():
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        (folder / (name.replace("_", "-") + ".md")).write_bytes(data)
    return tmp_path


def run(root, mode):
    return load_script().main(["--root", str(root), mode])
