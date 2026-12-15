"""Shared setup for the review-risk tests: run the script with a pinned git and project env."""

import importlib.util
import os
import subprocess
import sys

from src_no_test_helpers import RISK, SCRIPT, _env

INPUT = RISK.with_name("review_risk_input.py")


def rr(cwd, args, project_dir=None, script=RISK):
    """Run a script in cwd; CLAUDE_PROJECT_DIR is set or removed, never inherited."""
    env = _env(cwd)
    env.pop("GIT_CEILING_DIRECTORIES", None)  # let git discover the root from a subdirectory
    if project_dir is None:
        env.pop("CLAUDE_PROJECT_DIR", None)
    else:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return subprocess.run([sys.executable, str(script)] + list(args), cwd=str(cwd), env=env,
                          capture_output=True, text=True)


def src_no_test(cwd, args, project_dir=None):
    return rr(cwd, args, project_dir, script=SCRIPT)


def load_input():
    spec = importlib.util.spec_from_file_location("review_risk_input_t", INPUT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_range_in(repo, rng):
    """Call review_risk_input.read_range with cwd=repo and the pinned git env."""
    old_cwd, old_env = os.getcwd(), dict(os.environ)
    os.environ.update(_env(repo))
    os.chdir(str(repo))
    try:
        return load_input().read_range(rng)
    finally:
        os.chdir(old_cwd)
        os.environ.clear()
        os.environ.update(old_env)
