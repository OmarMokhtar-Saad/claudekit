"""build-changelog.py --release: where each file lands, and that a failed run changes nothing."""

import os
from unittest import mock

import pytest
from changelog_tree import BASE, SCRIPT, load_script, make_tree, run

REPO = SCRIPT.parent.parent


def _files(root):
    return sorted(p.name for p in (root / "changelog.d").iterdir())


def _text(root):
    return (root / "CHANGELOG.md").read_bytes().decode("utf-8")


def test_new_title_lands_before_the_next_section(tmp_path):
    root = make_tree(tmp_path, one="### Brand new\n- Added: n\n")
    assert run(root, "--release") == 0
    assert _text(root) == BASE.replace(
        "- Added: old two\n\n## [1.0.0]", "- Added: old two\n\n### Brand new\n- Added: n\n\n## [1.0.0]")
    assert _files(root) == ["README.md"]


def test_existing_title_goes_into_the_first_of_two_sections(tmp_path):
    base = BASE.replace("## [1.0.0]", "### Fixed\n- Fixed: again\n\n## [1.0.0]")
    root = make_tree(tmp_path, base, one="### Fixed\n- Fixed: new\n")
    assert run(root, "--release") == 0
    assert _text(root).startswith(base.split("- Fixed: old one\n")[0] + "- Fixed: old one\n- Fixed: new\n")
    assert _text(root).count("- Fixed: new") == 1


def test_two_fragments_with_a_new_title_share_a_section_in_file_order(tmp_path):
    root = make_tree(tmp_path, b_two="### Fresh\n- b\n", a_one="### Fresh\n- a\n")
    assert run(root, "--release") == 0
    assert "### Fresh\n- a\n- b\n" in _text(root)
    assert _text(root).count("### Fresh") == 1


@pytest.mark.parametrize("tail", ["\n", "", "\n\n\n"])
def test_unreleased_last_in_file_ends_with_one_newline(tmp_path, tail):
    base = "# C\n\n## [Unreleased]\n\n### Fixed\n- x" + tail
    root = make_tree(tmp_path, base, one="### New\n- y\n")
    assert run(root, "--release") == 0
    assert _text(root) == "# C\n\n## [Unreleased]\n\n### Fixed\n- x\n\n### New\n- y\n"


def test_fenced_headings_are_not_taken_as_headings(tmp_path):
    base = ("## [Unreleased]\n\n### Added\n- a\n```\n### Fixed\n## [9.9.9]\n```\n\n"
            "## [1.0.0]\n")
    root = make_tree(tmp_path, base, one="### Fixed\n- f\n")
    assert run(root, "--release") == 0
    assert _text(root) == base.replace("\n## [1.0.0]", "\n### Fixed\n- f\n\n## [1.0.0]")


def test_failed_replace_changes_nothing_and_a_rerun_adds_each_entry_once(tmp_path):
    root = make_tree(tmp_path, one="### N\n- one\n", two="### M\n- two\n")
    with mock.patch.object(os, "replace", side_effect=OSError("disk full")):
        assert run(root, "--release") == 1
    assert _text(root) == BASE
    assert _files(root) == ["README.md", "one.md", "two.md"]
    assert not (root / ".CHANGELOG.md.tmp").exists()
    assert run(root, "--release") == 0
    assert _text(root).count("- one") == 1 and _text(root).count("- two") == 1


def test_files_put_back_after_a_release_are_skipped_and_deleted(tmp_path, capsys):
    root = make_tree(tmp_path, one="### N\n- one\n  more\n")
    assert run(root, "--release") == 0
    done = _text(root)
    (root / "changelog.d" / "one.md").write_text("### N\n- one\n  more\n")
    assert run(root, "--release") == 0
    assert _text(root) == done and _files(root) == ["README.md"]
    assert "SKIP one.md: already in [Unreleased]" in capsys.readouterr().out


def test_partial_overlap_inserts_everything_and_warns(tmp_path, capsys):
    root = make_tree(tmp_path, one="### Fixed\n- Fixed: old one\n- Fixed: brand new\n")
    assert run(root, "--release") == 0
    assert _text(root).count("- Fixed: old one") == 2
    assert "- Fixed: brand new" in _text(root)
    assert 'WARNING one.md: some lines already appear under "Fixed"' in capsys.readouterr().err


@pytest.mark.parametrize("case", ["bad", "no_unreleased", "open_fence", "cr", "missing"])
def test_a_refused_release_changes_nothing(tmp_path, case):
    base = {"no_unreleased": "# C\n\n## [1.0.0]\n", "open_fence": "## [Unreleased]\n\n```\n",
            "cr": "## [Unreleased]\r\n"}.get(case, BASE)
    frags = {"good": "### G\n- g\n"}
    if case == "bad":
        frags["bad"] = "not a fragment\n"
    root = make_tree(tmp_path, None if case == "missing" else base, **frags)
    assert run(root, "--release") == 1
    assert _files(root) == sorted(["README.md"] + [k + ".md" for k in frags])
    if case != "missing":
        assert _text(root) == base


def test_no_fragments_is_a_clean_no_op(tmp_path, capsys):
    root = make_tree(tmp_path)
    assert run(root, "--release") == 0
    assert _text(root) == BASE
    assert "Nothing to release." in capsys.readouterr().out


def test_the_real_changelog_still_has_an_unreleased_line():
    lines = (REPO / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
    assert "## [Unreleased]" in lines
    assert load_script().FOLDER == "changelog.d"
