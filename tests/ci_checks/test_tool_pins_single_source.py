"""CI's tool versions come from scripts/ci-tool-pins.txt and nowhere disagrees with it."""

from __future__ import annotations

import re
from pathlib import Path

from ci_checks.helpers.loader import SCRIPTS

CI = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"


def _pins() -> dict:
    lines = (SCRIPTS / "ci-tool-pins.txt").read_text(encoding="utf-8").splitlines()
    return dict(ln.split("==") for ln in lines if ln and not ln.startswith("#"))


def _checks_job() -> str:
    text = CI.read_text(encoding="utf-8")
    return text.split("\n  checks:\n", 1)[1].split("\n  evals:\n", 1)[0]


def test_every_ruff_pin_in_ci_equals_the_pins_file():
    found = re.findall(r"ruff==([\w.]+)", CI.read_text(encoding="utf-8"))
    assert found
    assert set(found) == {_pins()["ruff"]}


def test_checks_job_installs_from_the_pins_file():
    job = _checks_job()
    assert "\n        run: pip install -r scripts/ci-tool-pins.txt\n" in job
    assert "ruff==" not in job and "mypy==" not in job


def test_pins_file_names_exactly_ruff_and_mypy():
    assert sorted(_pins()) == ["mypy", "ruff"]
