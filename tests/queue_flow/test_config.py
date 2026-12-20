import json
import os

import pytest

from claudekit.queue import config


def test_missing_file_gives_air_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = config.load(tmp_path / "none.json")
    assert cfg.role == "air" and cfg.air_host is None and cfg.trunk == {}
    assert cfg.state_dir == tmp_path / ".claude/queue/state"
    assert cfg.read_dir() == cfg.state_dir


def test_pro_role_reads_the_mirror(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"role": "pro", "mirror_dir": str(tmp_path / "m"),
                                "air_host": "box", "trunk": {"demo": "dev"}}))
    cfg = config.load(path)
    assert cfg.read_dir() == tmp_path / "m"
    assert (cfg.air_host, cfg.trunk) == ("box", {"demo": "dev"})


@pytest.mark.parametrize("text", ["{bad", "[1]", '{"role": "x"}', '{"trunk": {"a": 1}}',
                                  '{"state_dir": 5}'])
def test_bad_config_raises(tmp_path, text):
    path = tmp_path / "c.json"
    path.write_text(text)
    with pytest.raises(config.ConfigError):
        config.load(path)


def test_default_path_uses_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg_dir = tmp_path / ".claude" / "queue"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.json").write_text('{"role": "pro"}')
    assert config.load(None).role == "pro"
    assert os.environ["HOME"] == str(tmp_path)
