"""Hardening of scripts/build-changelog.py: case, fenced blanks, control chars, --root, unsafe target."""

import os
import stat

import pytest
from changelog_tree import BASE, load_script, make_tree, run

FENCED = "### T\n- a\n  ```\n  x\n\n  y\n  ```\n"


def _text(root):
    return (root / "CHANGELOG.md").read_text(encoding="utf-8")


def test_lowercase_title_joins_the_existing_section(tmp_path):
    root = make_tree(tmp_path, one="### fixed\n- Fixed: lower\n")
    assert run(root, "--release") == 0
    text = _text(root)
    assert "- Fixed: old one\n- Fixed: lower\n" in text
    assert "### fixed" not in text


def test_titles_differing_only_in_case_share_one_new_section(tmp_path):
    root = make_tree(tmp_path, a_one="### Brand\n- a\n", b_two="### BRAND\n- b\n")
    assert run(root, "--release") == 0
    text = _text(root)
    assert text.count("### Brand\n- a\n- b\n") == 1
    assert "### BRAND" not in text


def test_blank_line_inside_an_indented_fence_is_accepted_and_released(tmp_path):
    root = make_tree(tmp_path, one=FENCED)
    assert run(root, "--check") == 0
    assert run(root, "--release") == 0
    assert "  ```\n  x\n\n  y\n  ```\n" in _text(root)


def test_blank_line_after_the_fence_closes_is_still_rejected(tmp_path, capsys):
    root = make_tree(tmp_path, one="### T\n- a\n  ```\n  x\n  ```\n\n- b\n")
    assert run(root, "--check") == 1
    assert "blank line inside the body" in capsys.readouterr().err


def test_a_fence_left_open_around_a_blank_line_is_unbalanced(tmp_path, capsys):
    root = make_tree(tmp_path, one="### T\n- a\n  ```\n\n  x\n")
    assert run(root, "--check") == 1
    assert "unbalanced code fence" in capsys.readouterr().err


def test_a_released_fence_with_a_blank_line_is_skipped_on_rerun(tmp_path, capsys):
    root = make_tree(tmp_path, one=FENCED)
    assert run(root, "--release") == 0
    after_first = _text(root)
    (root / "changelog.d" / "one.md").write_text(FENCED, encoding="utf-8")
    capsys.readouterr()
    assert run(root, "--release") == 0
    assert "SKIP one.md: already in [Unreleased]" in capsys.readouterr().out
    assert _text(root) == after_first


@pytest.mark.parametrize("ch", ["\x00", "\x07", "\x1b", "\x0b", "\x7f"])
def test_control_characters_are_refused(tmp_path, capsys, ch):
    root = make_tree(tmp_path, one=f"### T\n- a{ch}b\n".encode("utf-8"))
    assert run(root, "--check") == 1
    err = capsys.readouterr().err
    assert "one.md" in err
    assert f"control character U+{ord(ch):04X}" in err
    assert "line 2" in err


def test_a_nul_fragment_is_never_released(tmp_path):
    root = make_tree(tmp_path, one=b"### T\n- a\x00b\n")
    assert run(root, "--release") == 1
    data = (root / "CHANGELOG.md").read_bytes()
    assert data == BASE.encode()
    assert b"\x00" not in data
    assert (root / "changelog.d" / "one.md").exists()


def test_tab_and_non_ascii_text_stay_accepted(tmp_path):
    root = make_tree(tmp_path, one="### T\n- a\tb café\n")
    assert run(root, "--check") == 0


@pytest.mark.parametrize("mode", ["--check", "--release", "--released"])
def test_nonexistent_root_is_a_usage_error(tmp_path, capsys, mode):
    with pytest.raises(SystemExit) as info:
        load_script().main(["--root", str(tmp_path / "nope"), mode])
    assert info.value.code == 2
    assert "nope" in capsys.readouterr().err


def test_a_file_as_root_is_a_usage_error(tmp_path):
    plain = tmp_path / "plain"
    plain.write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit) as info:
        load_script().main(["--root", str(plain), "--check"])
    assert info.value.code == 2


def test_read_only_changelog_is_refused_and_untouched(tmp_path, capsys):
    root = make_tree(tmp_path, one="### T\n- a\n")
    target = root / "CHANGELOG.md"
    os.chmod(target, 0o444)
    assert run(root, "--release") == 1
    assert "read-only" in capsys.readouterr().err
    assert target.read_bytes() == BASE.encode()
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o444
    assert (root / "changelog.d" / "one.md").exists()


def test_symlinked_changelog_is_refused_and_untouched(tmp_path, capsys):
    root = make_tree(tmp_path, None, one="### T\n- a\n")
    real = tmp_path / "real.md"
    real.write_bytes(BASE.encode())
    (root / "CHANGELOG.md").symlink_to(real)
    assert run(root, "--release") == 1
    assert (root / "CHANGELOG.md").is_symlink()
    assert real.read_bytes() == BASE.encode()
    assert "symlink" in capsys.readouterr().err


def test_hard_linked_changelog_is_refused_and_untouched(tmp_path, capsys):
    root = make_tree(tmp_path, one="### T\n- a\n")
    twin = tmp_path / "twin.md"
    os.link(root / "CHANGELOG.md", twin)
    assert run(root, "--release") == 1
    assert twin.read_bytes() == BASE.encode()
    assert "hard link" in capsys.readouterr().err


def test_a_release_keeps_the_changelog_mode(tmp_path):
    root = make_tree(tmp_path, one="### T\n- a\n")
    target = root / "CHANGELOG.md"
    os.chmod(target, 0o640)
    old = os.umask(0o022)
    try:
        assert run(root, "--release") == 0
    finally:
        os.umask(old)
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o640
    assert "- a\n" in _text(root)
