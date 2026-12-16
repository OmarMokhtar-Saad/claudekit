"""install.sh prints the hook count the docs publish (gen-docs count_hooks)."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
GEN_DOCS = REPO / "scripts" / "gen-docs.py"
# Immutable stub bodies for an unusable counter.
STUBS = (
    "import sys\nsys.exit(3)\n",
    "print('oops')\n",
)


def _install(kit, project):
    project.mkdir()
    r = subprocess.run(
        ["bash", str(kit / "install.sh"), str(project), "--full", "--yes", "--force"],
        capture_output=True, text=True, timeout=600,
        env=dict(os.environ, ECC_HOOK_PROFILE="minimal"))
    return r.returncode, r.stdout + r.stderr


def _printed(out):
    m = re.search(r"(\d+) (hooks|hook scripts) installed", out)
    assert m, out
    return int(m.group(1)), m.group(2)


def _cli_count(hooks_dir):
    r = subprocess.run([sys.executable, str(GEN_DOCS), "--count-hooks", str(hooks_dir)],
                       capture_output=True, text=True, check=True)
    return int(r.stdout)


def _exec_count(hooks_dir):
    n = 0
    for f in Path(hooks_dir).iterdir():
        if f.is_file() and f.read_text(errors="replace").startswith("#!"):
            n += 1
    return n


def _kit_without_scripts(tmp_path):
    kit = tmp_path / "kit"
    kit.mkdir()
    shutil.copy2(REPO / "install.sh", kit / "install.sh")
    shutil.copytree(REPO / ".claude", kit / ".claude", symlinks=True)
    shutil.copytree(REPO / "templates", kit / "templates", symlinks=True)
    return kit


def test_printed_count_equals_gen_docs_on_the_real_tree(tmp_path):
    project = tmp_path / "proj"
    rc, out = _install(REPO, project)
    assert rc == 0, out
    hooks = project / ".claude" / "hooks"
    assert hooks.is_dir()
    n, label = _printed(out)
    assert label == "hooks"
    assert n == _cli_count(hooks)
    assert n == _cli_count(REPO / ".claude" / "hooks")
    assert n != _exec_count(hooks)
    assert re.search(rf"^\s+- {n} hooks$", out, re.M)
    assert "hook scripts installed" not in out


def test_fallback_reports_the_executable_count(tmp_path):
    kit = _kit_without_scripts(tmp_path)
    project = tmp_path / "proj"
    rc, out = _install(kit, project)
    assert rc == 0, out
    hooks = project / ".claude" / "hooks"
    assert hooks.is_dir()
    n, label = _printed(out)
    assert label == "hook scripts"
    assert n == _exec_count(hooks)
    assert "including shared libraries" in out
    assert " hooks installed" not in out
    assert re.search(rf"^\s+- {n} hook scripts$", out, re.M)


@pytest.mark.parametrize("body", STUBS)
def test_an_unusable_counter_falls_back(tmp_path, body):
    kit = _kit_without_scripts(tmp_path)
    (kit / "scripts").mkdir()
    (kit / "scripts" / "gen-docs.py").write_text(body)
    project = tmp_path / "proj"
    rc, out = _install(kit, project)
    assert rc == 0, out
    n, label = _printed(out)
    assert label == "hook scripts"
    assert n == _exec_count(project / ".claude" / "hooks")
