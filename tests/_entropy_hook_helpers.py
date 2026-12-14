"""Shared temp-repo harness for the entropy pre-commit hook tests."""
import os
import random
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / ".claude" / "hooks" / "pre-commit.sh"
_ALNUM = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def random_value(n=40, seed=1234):
    """A runtime-generated secret-looking value (no literal in test source)."""
    rng = random.Random(seed)
    v = "".join(rng.choice(_ALNUM) for _ in range(n))
    return "A1" + v[2:]  # guarantee a letter and a digit


def _git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def make_hook_repo(tmp_path, src="link"):
    """Temp git repo holding a copy of the hook. src: link | none | a Path."""
    repo = tmp_path / "repo"
    (repo / ".claude" / "hooks").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    shutil.copy(HOOK, repo / ".claude" / "hooks" / "pre-commit.sh")
    if src == "link":
        os.symlink(REPO / "src", repo / "src")
    elif src != "none":
        shutil.copytree(src, repo / "src")
    return repo


def plant_yaml_secret(repo, value, name="client_secret"):
    (repo / "app.yaml").write_text(name + ": " + value + "\n")
    _git(repo, "add", "app.yaml")


def plant_quoted(repo, value, fname="settings.py", name="api_key"):
    q = chr(34)
    (repo / fname).write_text(name + " = " + q + value + q + "\n")
    _git(repo, "add", fname)


def run_hook(repo, path=None):
    env = dict(os.environ)
    env.update(ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=str(repo))
    if path is not None:
        env["PATH"] = path
    return subprocess.run(
        ["bash", str(repo / ".claude" / "hooks" / "pre-commit.sh")],
        cwd=repo, env=env, capture_output=True, text=True, timeout=60,
    )


def hook_log(repo):
    return (repo / ".claude" / "hooks" / "hooks.log").read_text()


def make_bin_without_python(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("bash", "git", "dirname", "date", "grep", "head", "cat",
                 "sed", "tr", "env", "mktemp", "rm"):
        real = shutil.which(tool)
        assert real, tool
        os.symlink(real, bindir / tool)
    return bindir
