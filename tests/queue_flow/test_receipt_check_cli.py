"""`ck receipt --check` for a scope-none receipt: real git, temp config."""
from __future__ import annotations

import json
from argparse import Namespace
from dataclasses import asdict

import pytest

from claudekit.cli.queue.ship import run_receipt_cmd
from claudekit.queue import receipt
from tests.queue_flow.helpers.gitfix import GitFix

GOOD = {"trunk": {"origin": "main"}}  # the fixture's repo name is `origin`
OTHER = {"trunk": {"other": "main"}}
BROKEN = {"role": "nobody"}
NO_LIST = "scope none: cannot list changed files"


def check(tmp_path, monkeypatch, name: str, cfg: dict, scope: str) -> int:
    fix = GitFix(tmp_path)
    fix.git("checkout", "-q", "-b", "work", cwd=fix.clone)
    sha = fix.commit({name: "changed\n"})
    folder = receipt.receipts_dir(fix.clone / ".git")
    folder.mkdir(parents=True)
    rec = receipt.Receipt(sha=sha, scope=scope, cmd="", exit=0, duration_s=0.0,
                          tests_ran=0 if scope == "none" else 1, rules_sha="",
                          at="2026-12-20T12:00:00Z")
    (folder / f"{sha}.json").write_text(json.dumps(asdict(rec)), encoding="utf-8")
    path = tmp_path / "queue.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.chdir(fix.clone)
    return run_receipt_cmd(Namespace(check=True, config=str(path)))


@pytest.mark.parametrize("name,cfg,scope,code,out", [
    ("docs/a.md", GOOD, "none", 0, "ok"),
    ("src/b.py", GOOD, "none", 1, "scope none needs a docs-only diff (src/b.py)"),
    ("docs/a.md", OTHER, "none", 1, NO_LIST),
    ("docs/a.md", BROKEN, "none", 1, NO_LIST),
    ("src/b.py", BROKEN, "affected", 0, "ok"),
])
def test_check(tmp_path, monkeypatch, capsys, name, cfg, scope, code, out):
    assert check(tmp_path, monkeypatch, name, cfg, scope) == code
    assert capsys.readouterr().out.strip() == out
