"""Shared setup for the src-no-test tests: real temp git repos and a subprocess runner."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".claude" / "operations" / "scripts" / "src-no-test.py"
RISK = ROOT / ".claude" / "operations" / "scripts" / "review-risk.py"
HOOK = ROOT / ".claude" / "hooks" / "pre-push.sh"

RED_LINE = ("ADVISORY src-without-test: 1 source file(s) changed, no test file changed "
            "(src/app.py). Add or update a test, or ignore if the change is behavior-neutral.\n")

# (path, is_test, is_source)
DETECTOR_TABLE = (
    ("tests/test_app.py", True, False), ("pkg/foo_test.go", True, False),
    ("web/a.spec.ts", True, False), ("web/b.test.tsx", True, False),
    ("src/FooTest.java", True, False), ("src/FooTest.kt", True, False),
    ("e2e/login.js", True, False), ("__tests__/a.js", True, False),
    ("lib/user_spec.rb", True, False), ("tests/helpers/util.py", False, False),
    ("tests/conftest.py", False, False), ("conftest.py", False, False),
    ("vendor/x.py", False, False), ("node_modules/y.js", False, False),
    ("src/app.py", False, True), ("src/app.ts", False, True), ("src/main.go", False, True),
    ("src/Foo.java", False, True), ("src/__init__.py", False, True),
    ("docs/x.py", False, False), ("README.md", False, False), ("config.json", False, False),
    ("ci.yaml", False, False), ("run.sh", False, False),
)


def _env(cwd):
    env = dict(os.environ)
    env.update({"GIT_CEILING_DIRECTORIES": str(Path(cwd).parent), "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@t", "ECC_HOOK_PROFILE": "standard"})
    return env


def git(cwd, *args):
    cmd = ("git", "-c", "commit.gpgsign=false") + args
    proc = subprocess.run(cmd, cwd=str(cwd), env=_env(cwd), capture_output=True, text=True,
                          check=True)
    return proc.stdout.strip()


def commit(repo, files, msg="c", delete=()):
    for rel, text in files.items():
        target = Path(repo) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    for rel in delete:
        (Path(repo) / rel).unlink()
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def make_repo(path, branch="main"):
    Path(path).mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    git(path, "symbolic-ref", "HEAD", "refs/heads/" + branch)
    commit(path, {"README.md": "x\n"}, "init")
    return Path(path)


def make_clone(tmp):
    remote = Path(tmp) / "remote.git"
    remote.mkdir()
    git(remote, "init", "-q", "--bare")
    work = make_repo(Path(tmp) / "work")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    return work


def run_script(cwd, *args, script=SCRIPT):
    return subprocess.run([sys.executable, str(script)] + list(args), cwd=str(cwd),
                          env=_env(cwd), stdin=subprocess.DEVNULL, capture_output=True,
                          text=True)


def load_script(path):
    spec = importlib.util.spec_from_file_location("src_no_test_under_test", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_risk():
    return load_script(RISK)


def table_failures(module):
    rv = load_risk()
    return [p for p, is_t, is_s in DETECTOR_TABLE
            if module.is_test_path(p) != is_t or module.is_source_path(p, rv) != is_s]
