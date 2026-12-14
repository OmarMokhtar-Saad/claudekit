"""build-changelog.py --check and --released: what counts as a well formed changelog file."""

import re
from pathlib import Path

import pytest
from changelog_tree import SCRIPT, load_script, make_tree, run

REPO = SCRIPT.parent.parent

BAD = {
    "empty": "",
    "whitespace": "  \n\n \n",
    "no_heading": "- Added: x\n",
    "empty_title": "### \n- Added: x\n",
    "title_only": "### Title\n",
    "text_outside": "### Title\nplain text\n",
    "extra_heading": "### Title\n- a\n## Other\n",
    "second_heading": "### Title\n- a\n### Again\n",
    "blank_inside": "### Title\n- a\n\n- b\n",
    "unbalanced_fence": "### Title\n- a\n  ```\n  code\n",
    "not_utf8": b"### Title\n- caf\xe9\n",
}


@pytest.mark.parametrize("key", sorted(BAD))
def test_bad_fragment_fails_and_is_named(tmp_path, capsys, key):
    root = make_tree(tmp_path, **{"bad_one": BAD[key]})
    assert run(root, "--check") == 1
    assert "bad-one.md" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["Foo.md", "notes.txt", ".gitkeep", ".DS_Store", "sub"])
def test_bad_entry_fails_and_is_named(tmp_path, capsys, name):
    root = make_tree(tmp_path)
    path = root / "changelog.d" / name
    path.mkdir() if name == "sub" else path.write_text("### T\n- a\n")
    assert run(root, "--check") == 1
    assert name in capsys.readouterr().err


def test_symlink_is_an_error(tmp_path, capsys):
    root = make_tree(tmp_path, real="### T\n- a\n")
    (root / "changelog.d" / "link.md").symlink_to(root / "changelog.d" / "real.md")
    assert run(root, "--check") == 1
    assert "link.md" in capsys.readouterr().err


def test_two_bad_files_are_both_reported(tmp_path, capsys):
    root = make_tree(tmp_path, one="", two="no heading\n")
    assert run(root, "--check") == 1
    err = capsys.readouterr().err
    assert "one.md" in err and "two.md" in err


def test_good_files_pass_and_readme_is_skipped(tmp_path, capsys):
    root = make_tree(tmp_path, one="### T\n- a\n  more\n  ```\n  x\n  ```\n", two="### U\n- b\n")
    assert run(root, "--check") == 0
    assert "OK: 2 changelog files are well formed." in capsys.readouterr().out


def test_missing_folder_passes(tmp_path):
    assert run(tmp_path, "--check") == 0


def test_crlf_is_accepted(tmp_path):
    root = make_tree(tmp_path, crlf=b"### T\r\n- a\r\n  b\r\n")
    assert run(root, "--check") == 0


def test_released_passes_on_missing_folder_and_readme_only(tmp_path):
    assert run(tmp_path, "--released") == 0
    assert run(make_tree(tmp_path), "--released") == 0


def test_released_fails_naming_the_leftover(tmp_path, capsys):
    root = make_tree(tmp_path, left="### T\n- a\n")
    assert run(root, "--released") == 1
    err = capsys.readouterr().err
    assert "left.md" in err and "--release before tagging" in err


@pytest.mark.parametrize("argv", [[], ["--check", "--release"]])
def test_modes_are_one_required_choice(tmp_path, argv):
    with pytest.raises(SystemExit) as stop:
        load_script().main(["--root", str(tmp_path), *argv])
    assert stop.value.code == 2


def test_manifest_does_not_ship_the_folder():
    lines = (REPO / "MANIFEST.in").read_text(encoding="utf-8").splitlines()
    assert not [ln for ln in lines if re.search(r"changelog\.d", ln)]
    assert Path(REPO / "changelog.d" / "README.md").is_file()
