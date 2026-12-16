"""Hook inventory completeness: every hook path that is declared must exist, and every
file in `.claude/hooks/` must be classified.

`test_structure.TestHookWiringIsHonest` proves hook-file -> wired. This file closes the
other directions:

* agent-frontmatter `hooks:` commands fail OPEN when their file is missing
  (`[ -f "$f" ] || exit 0`), so a renamed script silently disarms the guard unless a
  test checks the path;
* the owner pending-settings fixture names hook files nobody checks;
* non-script files in `.claude/hooks/` (config, data, docs) were never inventoried;
* every inert hook must carry a reason (data in `test_structure`).

Helpers take the tree root as a parameter so mutants can run on a tmp copy.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK_TOKEN = re.compile(r"\.claude/hooks/([A-Za-z0-9._-]+)")

HELPER = {"lib.sh", "plan-lib.sh", "reflection.py", "dispatch.sh",
          "dispatch_resolve.py", "output_filter.py",
          "git_state.py",  # imported by concurrency-guard.py (CE-P4)
          "git_state_args.py", "git_state_refs.py", "git_state_victims.py",  # imported by git_state.py
          "dod_cmd.py",  # imported by dod-stop-gate.py
          "dod_checks.py",  # imported by dod-stop-gate.py
          "dod_paths.py",  # imported by dod-stop-gate.py
          "dod_report.py",  # imported by dod-stop-gate.py
          "dod_loaders.py"}  # imported by dod-stop-gate.py
DATA = {"config.json", "output-filters.json", "dispatch-registry.json", "README.md"}


def _structure():
    spec = importlib.util.spec_from_file_location(
        "_structure_for_inventory", os.path.join(ROOT, "tests", "test_structure.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TestHookWiringIsHonest


def agent_frontmatter_hook_files(agents_dir):
    """Every `.claude/hooks/<name>` token in a frontmatter `hooks:` block."""
    found = set()
    for fname in sorted(os.listdir(agents_dir)):
        if not fname.endswith(".md"):
            continue
        with open(os.path.join(agents_dir, fname), encoding="utf-8") as fh:
            text = fh.read()
        if not text.startswith("---\n") or "\n---" not in text[4:]:
            continue
        front = text[4:text.index("\n---", 4)]
        if re.search(r"(?m)^hooks:\s*$", front):
            found.update(HOOK_TOKEN.findall(front))
    return found


def registry_files(registry_path):
    with open(registry_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {row["file"] for rows in doc.get("events", {}).values()
            for row in rows if isinstance(row, dict) and row.get("file")}


def settings_files(settings_path):
    with open(settings_path, encoding="utf-8") as fh:
        return set(HOOK_TOKEN.findall(fh.read()))


def missing_hook_files(names, hooks_dir):
    return sorted(n for n in names if not os.path.isfile(os.path.join(hooks_dir, n)))


def unclassified(entries, registered, wrapped, agent, inert):
    """Entries that fall in none of the classes; names, sorted."""
    known = set(registered) | set(wrapped) | set(agent) | set(inert) | HELPER | DATA
    return sorted(e for e in entries if e not in known)


RUNTIME_ARTIFACTS = {"__pycache__", ".state"}  # git-ignored, created when the hooks run (locally or by other tests)


def _entries(hooks_dir):
    """Hook-dir entries minus git-ignored runtime artifacts (__pycache__, .state, *.log)."""
    return sorted(
        e for e in os.listdir(hooks_dir)
        if e not in RUNTIME_ARTIFACTS and not e.endswith(".log")
    )


def _classify_real(registry_path):
    cls = _structure()
    hooks_dir = os.path.join(ROOT, ".claude", "hooks")
    hooks_dir_ = os.path.join(ROOT, ".claude", "hooks")
    published = [n for n in _entries(hooks_dir_) if n.endswith((".sh", ".py"))]
    registered = registry_files(registry_path) | settings_files(
        os.path.join(ROOT, ".claude", "settings.json"))
    agent = agent_frontmatter_hook_files(os.path.join(ROOT, ".claude", "agents"))
    wrapped = cls._wrapper_resolved(published)
    return hooks_dir, registered, wrapped, agent, set(cls.UNWIRED)


REGISTRY = os.path.join(ROOT, ".claude", "hooks", "dispatch-registry.json")


def _classify_real_args(registry_path):
    hooks_dir, registered, wrapped, agent, inert = _classify_real(registry_path)
    return _entries(hooks_dir), registered, wrapped, agent, inert


def test_agent_frontmatter_hook_files_exist():
    names = agent_frontmatter_hook_files(os.path.join(ROOT, ".claude", "agents"))
    assert names, "no agent frontmatter hooks found -- extraction idiom moved?"
    assert missing_hook_files(names, os.path.join(ROOT, ".claude", "hooks")) == []


def test_pending_fixture_hook_files_exist():
    with open(os.path.join(ROOT, "tests", "fixtures", "owner_settings_pending.json"),
              encoding="utf-8") as fh:
        names = set(HOOK_TOKEN.findall(fh.read()))
    assert missing_hook_files(names, os.path.join(ROOT, ".claude", "hooks")) == []


def test_hooks_dir_has_no_unclassified_file():
    hooks_dir, registered, wrapped, agent, inert = _classify_real(REGISTRY)
    assert unclassified(_entries(hooks_dir), registered, wrapped, agent, inert) == []


# ------------------------------------------------------------------ mutants ----

def test_mutant_unregistered_new_hook_is_reported():
    hooks_dir, registered, wrapped, agent, inert = _classify_real(REGISTRY)
    entries = _entries(hooks_dir) + ["zz-new-hook.py"]
    assert unclassified(entries, registered, wrapped, agent, inert) == ["zz-new-hook.py"]


def test_mutant_frontmatter_pointing_at_a_missing_file_is_reported(tmp_path):
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "a.md").write_text(
        "---\nname: a\nhooks:\n  Stop:\n    - hooks:\n        - type: command\n"
        "          command: 'f=\"$CLAUDE_PROJECT_DIR/.claude/hooks/zz-gone.py\"; "
        "[ -f \"$f\" ] || exit 0'\n---\nbody\n", encoding="utf-8")
    names = agent_frontmatter_hook_files(str(agents))
    assert names == {"zz-gone.py"}
    assert missing_hook_files(names, os.path.join(ROOT, ".claude", "hooks")) == [
        "zz-gone.py"]


def test_mutant_removed_registry_row_is_reported(tmp_path):
    victim = "read-window-guard.py"
    settings = settings_files(os.path.join(ROOT, ".claude", "settings.json"))
    assert victim not in settings, "pick a hook wired only through the registry"
    with open(REGISTRY, encoding="utf-8") as fh:
        doc = json.load(fh)
    for event, rows in doc["events"].items():
        doc["events"][event] = [r for r in rows if r.get("file") != victim]
    mutant = tmp_path / "dispatch-registry.json"
    mutant.write_text(json.dumps(doc), encoding="utf-8")
    assert victim not in unclassified(*_classify_real_args(REGISTRY))
    assert victim in unclassified(*_classify_real_args(str(mutant)))
