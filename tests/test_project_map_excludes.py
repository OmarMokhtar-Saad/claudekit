"""project-map in git mode: untracked excluded dirs stay out, tracked ones stay in."""
import subprocess

from _project_map_helpers import git_init, map_text, run, write


def _build(project):
    proc = run(["build"], project)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return map_text(project)


def test_untracked_node_modules_and_venv_are_not_mapped(tmp_path):
    """Old: untracked, non-ignored node_modules/ and venv/ files were mapped in git mode."""
    project = tmp_path / "proj"
    write(project, "pkg/a.py", "# Alpha\n")
    write(project, "node_modules/x/index.js", "var a = 1;\n")
    write(project, "venv/lib/y.py", "# Y\n")
    git_init(project)
    text = _build(project)
    assert "pkg/a.py" in text
    assert "node_modules/x/index.js" not in text
    assert "venv/lib/y.py" not in text


def test_tracked_build_dir_is_still_mapped(tmp_path):
    project = tmp_path / "proj"
    write(project, "build/out.py", "# Built\n")
    git_init(project)
    subprocess.run(["git", "add", "-A"], cwd=str(project), check=True)
    assert "build/out.py" in _build(project)
