"""Policy tests for ci.yml and security.yml: each check must kill its own mutant."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _workflow_policy import WORKFLOWS, violations  # noqa: E402

SEC, CI = "security.yml", "ci.yml"
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP_PY = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
UPLOAD = "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
PR_MAIN = "pull_request:\n    branches: [main]"
PUSH_MAIN = "push:\n    branches: [main]"
TOP_PERM = "permissions:\n  contents: read\n"
EVALS_PERM = "    permissions:\n      contents: read\n"

# (id, file, old text that must exist in the real file, replacement, expected check id)
MUTANTS = [
    ("sec_perm_write", SEC, TOP_PERM, "permissions:\n  contents: write\n", "perm"),
    ("sec_unpin_checkout", SEC, CHECKOUT, "actions/checkout@v7", "pin"),
    ("sec_unpin_upload", SEC, UPLOAD, "actions/upload-artifact@v7", "pin"),
    ("sec_pr_branch", SEC, PR_MAIN, "pull_request:\n    branches: [nope]", "trigger"),
    ("sec_push_branch", SEC, PUSH_MAIN, "push:\n    branches: [nope]", "trigger"),
    ("sec_no_schedule", SEC, "  schedule:\n    - cron: '0 6 * * 1'\n", "", "trigger"),
    ("sec_timeout", SEC, "timeout-minutes: 15", "timeout-minutes: 360", "timeout"),
    ("sec_persist", SEC, "persist-credentials: false", "persist-credentials: true", "persist"),
    ("sec_bandit_drop_ll", SEC, " -ll -f json", " -f json", "bandit"),
    ("sec_bandit_path_typo", SEC, "src/ -ll", "scriptz/ -ll", "bandit"),
    ("sec_pipaudit_drop_r", SEC, "pip-audit -r tests/requirements.txt", "pip-audit", "pipaudit"),
    ("sec_ignore_extra", SEC, "--ignore-vuln PYSEC-2026-1845",
     "--ignore-vuln PYSEC-0000-0000 --ignore-vuln PYSEC-2026-1845", "pipaudit"),
    ("sec_ignore_dropped", SEC, "--ignore-vuln PYSEC-2026-1845 ", "", "pipaudit"),
    ("ci_perm_write", CI, TOP_PERM, "permissions:\n  contents: write\n", "perm"),
    ("ci_evals_perm_write", CI, EVALS_PERM, "    permissions:\n      contents: write\n", "perm"),
    ("ci_evals_extra_write", CI, EVALS_PERM, EVALS_PERM + "      id-token: write\n", "perm"),
    ("ci_unpin_checkout", CI, CHECKOUT, "actions/checkout@v7", "pin"),
    ("ci_unpin_setup_python", CI, SETUP_PY, "actions/setup-python@v7", "pin"),
    ("ci_pr_branch", CI, PR_MAIN, "pull_request:\n    branches: [nope]", "trigger"),
    ("ci_push_branch", CI, PUSH_MAIN, "push:\n    branches: [nope]", "trigger"),
    ("ci_no_schedule", CI, "  schedule:\n    - cron: '17 1 * * *'\n", "", "trigger"),
    ("ci_timeout", CI, "timeout-minutes: 45", "timeout-minutes: 360", "timeout"),
    ("ci_persist", CI, "persist-credentials: false", "persist-credentials: true", "persist"),
]


def _text(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", [CI, SEC])
def test_real_workflows_have_no_violations(name):
    assert violations(name, _text(name)) == []


@pytest.mark.parametrize("mutant", MUTANTS, ids=[m[0] for m in MUTANTS])
def test_each_mutation_is_caught(mutant):
    _, name, old, new, check = mutant
    text = _text(name)
    assert old in text, "mutation target moved: %r is no longer in %s" % (old, name)
    found = violations(name, text.replace(old, new, 1))
    assert any(v.startswith(check + ":") for v in found), (
        "the %s check did not catch this mutant of %s: %s" % (check, name, found))
