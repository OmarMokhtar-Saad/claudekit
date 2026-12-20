"""launchd templates and the INSTALL.md Air section stay consistent."""
import plistlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "templates" / "launchd"
INSTALL = (ROOT / "docs" / "queue-flow" / "INSTALL.md").read_text(encoding="utf-8")
NAMES = ("com.claudekit.queue-dispatch", "com.claudekit.queue-mirror")


def load(name):
    raw = (TEMPLATES / (name + ".plist")).read_bytes()
    return plistlib.loads(raw), raw.decode("utf-8")


@pytest.mark.parametrize("name,interval", [(NAMES[0], 60), (NAMES[1], 30)])
def test_label_interval_and_env(name, interval):
    plist, text = load(name)
    assert plist["Label"] == name
    assert plist["StartInterval"] == interval
    assert set(plist["EnvironmentVariables"]) == {"PATH", "HOME"}
    assert "/Users/" not in text
    assert "GH_TOKEN" not in text and "token" not in text.lower()


def test_dispatch_runs_dispatch_as_queue_user():
    plist, _ = load(NAMES[0])
    assert plist["UserName"] == "__QUEUE_USER__" and plist["RunAtLoad"] is True
    assert plist["ProgramArguments"] == ["__CK_PATH__", "queue", "dispatch", "--config", "__CONFIG__"]


def test_mirror_uses_mirror_pull_not_raw_rsync():
    plist, text = load(NAMES[1])
    args = plist["ProgramArguments"]
    assert args[1:3] == ["queue", "mirror-pull"] and "rsync" not in text.lower()
    assert "--dest" in args and args[args.index("--dest") + 1] == "__MIRROR_DIR__"


def test_every_placeholder_is_documented():
    found = set()
    for name in NAMES:
        found |= set(re.findall(r"__[A-Z_]+__", load(name)[1]))
    assert found
    missing = sorted(p for p in found if p not in INSTALL)
    assert missing == []


def test_install_mirror_key_lines_force_a_command():
    lines = [ln for ln in INSTALL.splitlines() if "ck-queue-mirror" in ln]
    assert all("command=" in ln for ln in lines)


def test_install_never_suggests_rrsync():
    assert "rrsync" not in INSTALL.lower()
