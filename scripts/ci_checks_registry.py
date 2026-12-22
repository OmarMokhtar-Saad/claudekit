"""The checks of the CI `checks` job, as data, in `ci.yml` step order."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from ci_checks_guards import (
    guard_action_pins,
    guard_mcp_floating,
    guard_no_skip_permissions,
    guard_ops_scripts,
    guard_settings_hooks,
)

_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Check:
    id: str  # [a-z][a-z0-9-]{0,39}, without "checks:"
    label: str  # the CI step name it replaces
    kind: str  # "argv" or "guard" (nothing else)
    argv: Tuple[str, ...] = ()  # kind == "argv": full command, python included
    env: Tuple[Tuple[str, str], ...] = ()  # extra environment, immutable
    tool: Optional[str] = None  # "ruff" | "mypy" | "shellcheck": needs preflight
    guard: Optional[Callable[[Path], List[str]]] = None  # kind == "guard"


def _command(
    check_id: str,
    label: str,
    *argv: str,
    tool: Optional[str] = None,
    env: Tuple[Tuple[str, str], ...] = (),
) -> Check:
    return Check(check_id, label, "argv", argv=argv, env=env, tool=tool)


def _guard(check_id: str, label: str, guard: Callable[[Path], List[str]]) -> Check:
    return Check(check_id, label, "guard", guard=guard)


def _hook_scripts() -> Tuple[str, ...]:
    hooks = sorted((_ROOT / ".claude/hooks").glob("*.sh"))
    return tuple(path.relative_to(_ROOT).as_posix() for path in hooks)


def _code_checks(python: str) -> Tuple[Check, ...]:
    def script(check_id: str, label: str, name: str) -> Check:
        return _command(check_id, label, python, f"scripts/{name}.py", "--check")

    return (
        _command(
            "ruff", "ruff", python, "-m", "ruff", "check",
            "src/", "tests/", "scripts/", ".claude/operations/scripts/", tool="ruff",
        ),
        script("codex-mirror", "codex-mirror-drift", "gen-agents-mirror"),
        _command("mypy", "mypy", python, "-m", "mypy", "--no-site-packages", tool="mypy"),
        script("docs-counts", "Component counts match the filesystem", "gen-docs"),
        script("model-policy", "Model policy matches agent frontmatter", "gen-model-policy"),
        script("context-floor", "Always-on context floor within budget", "check-context-floor"),
        script("rule-owners", "Every rule has exactly one owner file", "check-rule-owners"),
        script(
            "plan-index",
            "Plan tree derives a lifecycle state (full history, no duplicate slugs)",
            "gen-plan-index",
        ),
        _command(
            "prompt-lint", "Prompt corpus lint (command budget, skill tool grants, triggers)",
            python, "-m", "claudekit.cli.main", "lint", env=(("PYTHONPATH", "src"),),
        ),
    )


def _asset_checks(python: str) -> Tuple[Check, ...]:
    def script(check_id: str, label: str, name: str) -> Check:
        return _command(check_id, label, python, f"scripts/{name}.py", "--check")

    return (
        _guard(
            "settings-hooks", "Every hook referenced in settings.json exists",
            guard_settings_hooks,
        ),
        _command(
            "shellcheck-install", "Check install script",
            "shellcheck", "install.sh", tool="shellcheck",
        ),
        _command(
            "shellcheck-hooks", "Check hook scripts",
            "shellcheck", *_hook_scripts(), tool="shellcheck",
        ),
        _guard(
            "no-skip-permissions", "No --dangerously-skip-permissions in shipped assets",
            guard_no_skip_permissions,
        ),
        _guard("ops-scripts", "Verify operations scripts", guard_ops_scripts),
        _command("install-help", "Test install script help", "bash", "install.sh", "--help"),
        script("registry", "Registry matches the filesystem (skills + agents)", "gen-registry"),
        script("kit-history", "Kit history covers the latest release", "gen-kit-history"),
        _guard("action-pins", "Every workflow action is SHA-pinned", guard_action_pins),
        _guard("mcp-pins", "MCP template carries no floating versions", guard_mcp_floating),
        script("changelog", "Changelog files are well formed", "build-changelog"),
    )


def build_checks(python: str) -> Tuple[Check, ...]:
    """Every check, in `ci.yml` order, run with the interpreter `python`."""
    return _code_checks(python) + _asset_checks(python)
