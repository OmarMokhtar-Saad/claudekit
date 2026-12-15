"""Command-line entry points for the security validators.

Exposed two ways:
  * ``claudekit check-command "<cmd>"`` / ``claudekit check-path <path>``
    (via ``claudekit.cli.main``), and
  * ``python3 -m claudekit.security check-command "<cmd>"`` (via ``__main__``),
    which the ``command-guard`` hook uses when the ``claudekit`` console script
    is not on PATH.

  * ``python3 -m claudekit.security scan-entropy [--root DIR]`` reads a unified
    diff on stdin and prints advisory entropy findings (never the value).

Exit codes: 0 = allowed, 2 = blocked (reason written to stderr).
``scan-entropy`` is advisory: it never exits 2, even on a crash.
"""

import json
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

from .command_validator import CommandValidator
from .entropy import format_finding, load_allow_paths, scan_diff
from .path_guard import PathGuard


def _project_config() -> Optional[Path]:
    """Locate the project's ``.claude/hooks/config.json``.

    Claude Code runs hooks with cwd = the session's cwd, which is the directory
    the session was STARTED in, not the repo root. A cwd-relative lookup made
    the guard silently ignore the project's policy for any session opened in a
    subdirectory: measured 2026-09-19, one session lost 5 of 17 Bash turns to
    ``cd``/``sort``/``sed`` refusals that the project's own config allowed.
    Prefer the harness's ``CLAUDE_PROJECT_DIR``, then walk up from cwd.
    """
    roots = []
    env_root = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_root:
        roots.append(Path(env_root))
    cwd = Path.cwd()
    roots.extend([cwd, *cwd.parents])
    for root in roots:
        cfg = root / ".claude" / "hooks" / "config.json"
        if cfg.is_file():
            return cfg
    return None


def _validator_from_project() -> CommandValidator:
    """Build a validator, honoring a project's config.json security section."""
    cfg = _project_config()
    if cfg is not None:
        try:
            return CommandValidator.from_config(json.loads(cfg.read_text()))
        except (json.JSONDecodeError, OSError):
            pass  # fall back to defaults rather than crash the guard
    return CommandValidator(safe_mode=False)


def check_command(command: str) -> int:
    ok, reason = _validator_from_project().validate(command)
    if ok:
        return 0
    sys.stderr.write(reason + "\n")
    return 2


def check_path(path: str) -> int:
    ok, reason = PathGuard().validate_path(path)
    if ok:
        return 0
    sys.stderr.write(reason + "\n")
    return 2


_ENTROPY_CAP = 20


def scan_entropy(argv: Sequence[str]) -> int:
    """Advisory scan of a diff on stdin. Always returns 0."""
    try:
        args = list(argv)
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
        if "--root" in args:
            i = args.index("--root")
            if i + 1 < len(args):
                root = Path(args[i + 1])
        buf = getattr(sys.stdin, "buffer", None)
        text = buf.read().decode("utf-8", "replace") if buf is not None else sys.stdin.read()
        findings = scan_diff(text, load_allow_paths(root))
        lines = [format_finding(f) for f in findings[:_ENTROPY_CAP]]
        if len(findings) > _ENTROPY_CAP:
            lines.append(f"entropy-advisory: {len(findings) - _ENTROPY_CAP} more not shown")
        if lines:
            sys.stdout.write("\n".join(lines) + "\n")
    except Exception as exc:  # advisory: never turn a commit red
        # stdout, not stderr: pre-commit.sh runs the scan with 2>/dev/null. Type name only, no content.
        sys.stdout.write(f"entropy-advisory: scan aborted ({type(exc).__name__})\n")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stderr.write("usage: check-command <cmd> | check-path <path> | scan-entropy\n")
        return 2
    sub, rest = argv[0], argv[1:]
    if sub == "check-command":
        return check_command(rest[0] if rest else "")
    if sub == "check-path":
        return check_path(rest[0] if rest else "")
    if sub == "scan-entropy":
        return scan_entropy(rest)
    sys.stderr.write(f"unknown subcommand: {sub}\n")
    return 2
