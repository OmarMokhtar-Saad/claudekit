"""What CI runs, for tests that used to grep ci.yml: ci.yml plus the ci-checks registry."""
from __future__ import annotations

from pathlib import Path

from ci_checks.helpers.loader import load_script

ROOT = Path(__file__).resolve().parents[3]


def _checks(monkeypatch):
    return load_script(monkeypatch, "ci_checks_registry").build_checks("PY")


def ci_commands(monkeypatch) -> str:
    """ci.yml plus, since ci.yml calls scripts/ci-checks.py, one line per argv check."""
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "scripts/ci-checks.py" in ci, "ci.yml no longer runs scripts/ci-checks.py"
    return ci + "\n" + "\n".join(" ".join(c.argv) for c in _checks(monkeypatch) if c.kind == "argv")


def lint_source(label: str, rel: str, monkeypatch) -> str:
    """The text that declares a lint scope: what CI runs for "CI", else the file `rel`."""
    return ci_commands(monkeypatch) if label == "CI" else (ROOT / rel).read_text(encoding="utf-8")


def mypy_args(monkeypatch) -> list:
    """The arguments after `mypy` in the registry's single mypy check."""
    argv = [c.argv for c in _checks(monkeypatch) if c.id == "mypy"]
    assert len(argv) == 1, "CI (scripts/ci_checks_registry.py) has no single mypy check"
    return list(argv[0][argv[0].index("mypy") + 1:])
