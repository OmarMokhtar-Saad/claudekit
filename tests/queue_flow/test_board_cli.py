import glob
from pathlib import Path

import pytest

from queue_flow.helpers.board_fixture import run_ck, seed, three_state_queue

REPO = Path(__file__).resolve().parents[2]


def _tree(root: Path):
    return sorted((str(p), p.read_bytes() if p.is_file() else b"") for p in root.rglob("*"))


def _state(tmp_path: Path) -> Path:
    state = tmp_path / "state"
    seed(state, three_state_queue())
    return state


def test_stdout_mode_prints_html_and_writes_nothing(tmp_path):
    state = _state(tmp_path)
    before = _tree(state)
    out = run_ck(tmp_path, "board", "--root", str(state))
    assert out.returncode == 0 and out.stdout.startswith("<!doctype html>")
    assert _tree(state) == before


def test_out_writes_file_and_leaves_state_untouched(tmp_path):
    state = _state(tmp_path)
    before = _tree(state)
    target = tmp_path / "board.html"
    out = run_ck(tmp_path, "board", "--root", str(state), "--out", str(target))
    assert out.returncode == 0 and "id=\"repo-demo\"" in target.read_text()
    assert _tree(state) == before


def _refuse_cases(tmp_path: Path, state: Path):
    link = tmp_path / "link.html"
    link.symlink_to(state / "demo.json")
    (state / ".lock").write_text("")
    return [state / "demo.json", state / "Demo.JSON", state / ".." / state.name / "demo.json",
            link, state / ".lock", state]


def test_out_into_queue_state_is_refused(tmp_path):
    state = _state(tmp_path)
    for target in _refuse_cases(tmp_path, state):
        before = _tree(state)
        out = run_ck(tmp_path, "board", "--root", str(state), "--out", str(target))
        assert out.returncode == 2, target
        assert "would overwrite queue state" in out.stderr
        assert _tree(state) == before, target


@pytest.mark.parametrize("name", ["board.html", "Board.HTML"])
def test_html_name_inside_state_dir_is_allowed(tmp_path, name):
    state = _state(tmp_path)
    out = run_ck(tmp_path, "board", "--root", str(state), "--out", str(state / name))
    assert out.returncode == 0
    assert (state / name).read_text().startswith("<!doctype html>")


def test_corrupt_state_returns_2_and_keeps_existing_output(tmp_path):
    state = _state(tmp_path)
    (state / "demo.json").write_text("{not json")
    target = tmp_path / "board.html"
    target.write_text("old board")
    out = run_ck(tmp_path, "board", "--root", str(state), "--out", str(target))
    assert out.returncode == 2
    assert target.read_text() == "old board"


def test_template_is_declared_as_package_data():
    # stdlib tomllib (3.11+): setuptools is not a declared test dependency
    tomllib = pytest.importorskip("tomllib")
    cfg = tomllib.loads((REPO / "pyproject.toml").read_text())
    patterns = cfg["tool"]["setuptools"]["package-data"]["claudekit.queue"]
    base = REPO / "src" / "claudekit" / "queue"
    found = {Path(p).relative_to(base).as_posix() for pat in patterns
             for p in glob.glob(str(base / pat))}
    assert "templates/board.html" in found
