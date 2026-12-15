"""install.sh must ignore the runtime state hooks write in the target project."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASH = shutil.which("bash")
GIT = shutil.which("git")
pytestmark = pytest.mark.skipif(BASH is None or GIT is None, reason="needs bash and git")

PATHS = [
    ".claude/state/tasks/s1.json",
    ".claude/hooks/.state/read-dedupe-sx.json",
    ".claude/runtime/loop-detect-x.json",
    ".claude/project-map.md",
    ".claude/project-map.cache.json",
    ".claude/session-receipt.json",
    ".claude/hooks/__pycache__/x.pyc",
]
ENTRIES = [".claude/state/", ".claude/hooks/.state/", ".claude/runtime/",
           ".claude/project-map.md", ".claude/project-map.cache.json",
           ".claude/session-receipt.json", "__pycache__/"]


def _install(target):
    env = dict(os.environ, ECC_HOOK_PROFILE="minimal")
    r = subprocess.run([BASH, str(ROOT / "install.sh"), str(target), "--minimal",
                        "--force", "--yes"], capture_output=True, text=True, env=env,
                       timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr


def _git(target, *args):
    return subprocess.run([GIT, *args], cwd=str(target), capture_output=True, text=True)


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    target = tmp_path_factory.mktemp("gi") / "proj"
    target.mkdir()
    _git(target, "init", "-q")
    _install(target)
    return target


@pytest.mark.parametrize("rel", PATHS)
def test_installed_gitignore_ignores_runtime_state_hooks_write(project, rel):
    """Old behaviour: the install block listed only 10 paths, so .claude/state/,
    .claude/hooks/.state/, .claude/runtime/, project-map.*, session-receipt.json and
    __pycache__/ showed up in `git status`."""
    f = project / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x")
    assert _git(project, "check-ignore", "-q", rel).returncode == 0
    assert rel not in _git(project, "status", "--porcelain", "-uall").stdout


def test_reinstall_adds_only_missing_entries_once(tmp_path):
    """Old behaviour n/a (idempotence guard for the new entries)."""
    target = tmp_path / "proj"
    target.mkdir()
    _git(target, "init", "-q")
    (target / ".gitignore").write_text(".claude/state/\nnode_modules/\n")
    _install(target)
    _install(target)
    lines = (target / ".gitignore").read_text().splitlines()
    assert "node_modules/" in lines
    for entry in ENTRIES:
        assert lines.count(entry) == 1, entry
