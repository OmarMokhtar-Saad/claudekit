"""runner_config: the suite_workers key (0 = today's single pass)."""
from __future__ import annotations

import json

import pytest

from claudekit.queue import runner_config


def load(tmp_path, **extra):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"repo_dir": str(tmp_path / "repo"), **extra}), encoding="utf-8")
    return runner_config.load(path)


def test_default_is_zero(tmp_path):
    assert load(tmp_path).suite_workers == 0


@pytest.mark.parametrize("value", [0, 6, 32])
def test_in_range_reaches_the_config(tmp_path, value):
    assert load(tmp_path, suite_workers=value).suite_workers == value


@pytest.mark.parametrize("value", [-1, 33, "4", True, 2.5])
def test_out_of_range_or_wrong_type_is_rejected(tmp_path, value):
    with pytest.raises(runner_config.ConfigError):
        load(tmp_path, suite_workers=value)
