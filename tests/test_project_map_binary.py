"""project-map reports files it cannot read as text (UTF-16, NUL heads) instead of hiding them."""
from _project_map_helpers import map_text, run, write


def _project(tmp_path, with_utf16=True):
    project = tmp_path / "proj"
    write(project, "a.py", '"""Alpha module."""\nX = 1\n')
    if with_utf16:
        write(project, "utf16.py", "# hi\n".encode("utf-16"))
    return project


def test_utf16_file_is_reported_not_silent(tmp_path):
    project = _project(tmp_path)
    first = run(["build"], project)
    assert "1 binary" in first.stdout, first.stdout + first.stderr
    text = map_text(project)
    assert "utf16.py" not in text and "a.py" in text
    assert "1 binary" in run(["build"], project).stdout


def test_no_binary_count_when_none(tmp_path):
    project = _project(tmp_path, with_utf16=False)
    assert "binary" not in run(["build"], project).stdout
