"""Fake fleet for fleet-sync whole-run tests: a temporary HOME, run as a subprocess.

fleet_sync_config binds ROOT at import from HOME, so patching in-process would still read the
real ~/IdeaProjects. Every run here is a child process with HOME and TMPDIR under tmp, and the
driver asserts `fs.ROOT` is inside that HOME before it calls main().
"""

import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / ".claude" / "operations" / "scripts"
ANCHOR = ("- **differential-security-review** — load when reviewing a diff or PR "
          "for security regressions")
KIT_SETTINGS = '{\n  "autoCompactWindow": 150000\n}\n'
REVIEWER = "# Code reviewer\n\n" + ANCHOR + "\n"

DRIVER = """
import importlib.util, os, sys
sys.path.insert(0, {scripts!r})
spec = importlib.util.spec_from_file_location("fs", {script!r})
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)
assert fs.ROOT == {root!r}, fs.ROOT
sys.argv = ["fleet-sync.py"] + {args!r}
{extra}
sys.exit(fs.main())
"""


def make_fleet(tmp, projects):
    """projects: {name: {relative path: bytes}}. Returns the fake HOME."""
    home = Path(tmp) / "home"
    kit = home / "IdeaProjects" / "claudekit" / ".claude"
    (kit / "skills").mkdir(parents=True)
    (kit / "settings.json").write_text(KIT_SETTINGS)
    (Path(tmp) / "tmp").mkdir(exist_ok=True)
    for name, files in projects.items():
        for rel, data in files.items():
            target = home / "IdeaProjects" / name / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    return home


def run_fleet(tmp, *args, extra=""):
    """Run fleet-sync main() in a child under the fake HOME; `extra` is code run before main."""
    home = Path(tmp) / "home"
    report = Path(tmp) / "report.md"
    root = str(home / "IdeaProjects")
    argv = list(args) + ["--report", str(report)]
    code = DRIVER.format(scripts=str(SCRIPTS), script=str(SCRIPTS / "fleet-sync.py"),
                         root=root, args=argv, extra=extra)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home),
           "TMPDIR": str(Path(tmp) / "tmp")}
    return subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True,
                          text=True, timeout=120)
