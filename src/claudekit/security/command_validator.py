"""Command validation for hook execution.

This is a **denylist speed bump, not a sandbox**. It raises the cost of an
accidental or low-effort destructive command; it does not contain a determined
adversary (obfuscation, novel interpreters, and env-dependent expansion can all
evade a static check). For real isolation use OS-level sandboxing.

The validator inspects *every* command in a chain (``a && b``, ``a | b``,
``a; b``) plus the contents of command substitutions (``$(...)``, backticks),
rather than only the first word of the string.
"""

import re
import shlex
from typing import List, Optional, Set, Tuple, Union

# isort: off
from .command_rules import (  # noqa: F401
    _ENV_ASSIGN_RE, _EXEC_STEERING_ENV_NAMES, _REDIRECTS, _SAFE_ENV_ASSIGN_NAMES, _SEPARATORS,
    _SHELL_BUILTIN_DENY, BLOCKLIST, DANGEROUS_PATTERNS, DEFAULT_ALLOWLIST)
from .git_checks import (  # noqa: F401
    _git_restore_args, _git_restore_violation, credential_url_violation)
from .heredoc import _quoted_heredoc_delimiters, _strip_quoted_heredoc_bodies  # noqa: F401
from .heredoc_ask import ASK_PREFIX, heredoc_ask_reason
from .shell_parse import (  # noqa: F401
    _expansion_stripped_base, _split_unquoted_newlines, _strip_adjacent_fds,
    command_substitutions, split_segments)
# isort: on


__all__ = [
    "BLOCKLIST", "CommandValidator", "DANGEROUS_PATTERNS", "DEFAULT_ALLOWLIST",
    "credential_url_violation", "_ENV_ASSIGN_RE", "_EXEC_STEERING_ENV_NAMES",
    "_REDIRECTS", "_SAFE_ENV_ASSIGN_NAMES", "_SEPARATORS", "_SHELL_BUILTIN_DENY",
    "_expansion_stripped_base", "_git_restore_args", "_git_restore_violation",
    "_quoted_heredoc_delimiters", "_split_unquoted_newlines", "_strip_adjacent_fds",
    "_strip_quoted_heredoc_bodies",
]


class CommandValidator:
    """Validates shell commands against a denylist/allowlist policy."""

    def __init__(self, allowlist: Optional[Set[str]] = None,
                 blocklist: Optional[Set[str]] = None,
                 safe_mode: bool = True,
                 project_tools: Optional[Set[str]] = None):
        self.allowlist = allowlist or DEFAULT_ALLOWLIST
        self.blocklist = blocklist or BLOCKLIST
        self.safe_mode = safe_mode
        # security.projectTools: heads that drive a DEVICE or a build sandbox rather than
        # the host (adb, emulator, gradle, ./gradlew, xcrun). Stored as basenames so
        # `./gradlew` and `/usr/bin/adb` both register. Empty by default, and with no entry
        # every branch below behaves exactly as it did before this key existed.
        self.project_tools = {t.split("/")[-1].strip("\\")
                              for t in (project_tools or set())}

    def _is_project_tool(self, base: str) -> bool:
        """True when `base` names a declared security.projectTools head."""
        return bool(self.project_tools) and base in self.project_tools

    def _all_heads_are_project_tools(self, command: str) -> bool:
        """True when EVERY segment of `command` is run by a declared project tool.

        Gates the whole-command host-pattern scan, and nothing else. That scan is
        host-scoped by construction (`[^;&|]*` spans a line), so it can only be skipped
        when nothing in the command runs on the host outside a project tool: one
        non-project segment (`adb shell ls; find /tmp -delete`) brings it straight back.

        Deliberately conservative - returns False (i.e. KEEPS the host scan) when:
          * no project tool is declared;
          * the command carries a substitution, whose payload is only blocklist-checked;
          * the command carries a redirect, whose target `_split_segments` drops;
          * a head's expansion-stripped spelling differs from its token (`$()adb`).
        """
        if not self.project_tools:
            return False
        if self._command_substitutions(command) or re.search(r'[<>]', command):
            return False
        saw_segment = False
        for line in _split_unquoted_newlines(command):
            if not line.strip():
                continue
            try:
                segments = self._split_segments(line)
            except ValueError:
                return False
            for parts in segments:
                while parts and _ENV_ASSIGN_RE.match(parts[0]):
                    parts = parts[1:]
                if not parts:
                    continue
                saw_segment = True
                base = parts[0].split("/")[-1].strip("\\")
                if not self._is_project_tool(base):
                    return False
                if _expansion_stripped_base(parts) != base:
                    return False
        return saw_segment

    def validate(self, command: str) -> Tuple[bool, str]:
        """Validate a command string.

        Returns:
            (is_valid, reason) tuple.
        """
        if not command or not command.strip():
            return False, "Empty command"

        # 1. Whole-command dangerous patterns (redirects, eval/exec, IFS
        #    evasion, interpreter smuggling, fork bombs).
        #
        #    Skipped only when every segment head is a declared security.projectTools
        #    entry: these patterns describe the HOST, and `adb shell find /sdcard -delete`
        #    is an argument handed to a device, not a host find. The substitution scan,
        #    the segmentation and the blocklist below all still run.
        if not self._all_heads_are_project_tools(command):
            for pattern, label in DANGEROUS_PATTERNS:
                if re.search(pattern, command):
                    return False, f"Dangerous pattern ({label})"
            if _git_restore_violation(command):
                return False, ("Dangerous pattern (git restore overwrites uncommitted "
                               "work; only pure --staged unstaging is allowed — "
                               "commit/stash first, or the user runs it manually)")
            reason = credential_url_violation(command)
            if reason:
                return False, f"Dangerous pattern ({reason})"

        # 2/3. Newlines separate commands, and shlex does not report a BARE one: with
        #      whitespace_split its default whitespace (" \t\r\n") swallows it, so
        #      `ls\nrm -rf /` collapsed into ONE segment with base `ls` and was ALLOWED -
        #      a blocklist bypass. (The "\n" entry in _SEPARATORS was NOT dead code: posix
        #      shlex does emit a literal "\n" token for an ESCAPED newline, which is how
        #      line-continued commands segmented. It is unreachable only after this change;
        #      see the note beside it.) Validate each line separately.
        #
        #      The split is QUOTE-AWARE: a newline inside quotes belongs to an ARGUMENT,
        #      not a new command. `git commit -m "subject\n\nCo-Authored-By: ..."` is the
        #      everyday case - a naive command.split("\n") rejects it, because line 2's
        #      base command is `Co-Authored-By:`. Quoted content was already treated as an
        #      argument before this change, so honouring quotes here hides nothing new.
        #
        #      This loop MUST stay below the whole-string checks above. Those patterns are
        #      whole-string by construction - `[^;&|]*` spans a newline - and they are the
        #      ONLY thing standing between `git reset\n--hard` and ALLOW when
        #      safe_mode=False, where the allowlist check is skipped entirely.
        #
        #      The bodies of QUOTED heredocs (`<<'EOF'`) are blanked before the split.
        #      bash expands nothing in them, so they are stdin DATA, not shell - and
        #      parsing them as shell refused real commands: any apostrophe in a body
        #      produced `Malformed command (No closing quotation)`. Only this loop sees
        #      the stripped string; every whole-command check above reads the original,
        #      and _all_heads_are_project_tools deliberately does not strip either.
        for line in _split_unquoted_newlines(_strip_quoted_heredoc_bodies(command)):
            if not line.strip():
                continue
            ok, reason = self._validate_line(line)
            if not ok:
                return ok, reason

        ask = heredoc_ask_reason(command)  # AFTER every deny, so a refusal keeps its own reason
        return (False, f"{ASK_PREFIX} ({ask})") if ask else (True, "OK")

    def _validate_line(self, command: str) -> Tuple[bool, str]:
        """Substitution scan + segmentation for a single newline-free line."""
        # Command-substitution payloads: blocklist only, so `$(date)` passes.
        for inner in self._command_substitutions(command):
            ok, reason = self._validate_segment(inner, blocklist_only=True)
            if not ok:
                return False, f"In command substitution: {reason}"

        try:
            segments = self._split_segments(command)
        except ValueError as exc:
            # Report the cause shlex actually gave. The old text always said "unmatched
            # quotes", which is wrong for a trailing backslash (`No escaped character`) -
            # a security control should not assert a cause it did not check.
            return False, f"Malformed command ({exc})"

        if not segments:
            return False, "Empty command after parsing"

        for seg in segments:
            ok, reason = self._validate_segment(seg)
            if not ok:
                return False, reason
        return True, "OK"

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _command_substitutions(command: str) -> List[str]:
        """Extract the payloads of `$(...)` and backtick substitutions."""
        return command_substitutions(command)

    @staticmethod
    def _split_segments(command: str) -> List[List[str]]:
        """Tokenize and split into per-command segments (see shell_parse.split_segments)."""
        return split_segments(command)

    def _validate_segment(self, segment: Union[str, List[str]],
                          blocklist_only: bool = False) -> Tuple[bool, str]:
        """Validate a single command segment (a token list or raw string)."""
        if isinstance(segment, str):
            try:
                parts = shlex.split(segment)
            except ValueError:
                return False, "Malformed command (unmatched quotes)"
        else:
            parts = segment

        if not parts:
            return True, "OK"

        if all(_ENV_ASSIGN_RE.match(p) for p in parts):
            names = [p.split("=", 1)[0] for p in parts]
            steering = [n for n in names
                        if n.upper() in _EXEC_STEERING_ENV_NAMES
                        or n.lower().startswith("npm_config_")]
            if self.safe_mode and steering:
                return False, f"Dangerous pattern (environment override: {steering[0]})"
            return True, "OK"

        while parts and _ENV_ASSIGN_RE.match(parts[0]):
            name = parts[0].split("=", 1)[0]
            if self.safe_mode and name not in _SAFE_ENV_ASSIGN_NAMES:
                return False, f"Dangerous pattern (environment override: {name})"
            parts = parts[1:]
        if not parts:
            # A bare assignment (`CI=1`) runs no command.
            return True, "OK"

        base = parts[0].split("/")[-1].strip("\\")
        # Versioned interpreters (`python3.12`, Homebrew's `python3.14`) are the
        # same tool as `python3` for allow/block purposes; multi-Python machines
        # otherwise get spurious "not in allowlist" rejections per interpreter.
        normalized = re.sub(r'^(python|pip)3\.\d+$', r'\g<1>3', base)

        # The expansion-stripped spelling is checked against the deny lists FIRST and
        # separately: `$()rm` and ``rm` are `rm` to bash, whatever the token looks like here.
        deny_base = _expansion_stripped_base(parts)
        if deny_base in _SHELL_BUILTIN_DENY:
            return False, f"Dangerous pattern ({deny_base})"
        if deny_base in self.blocklist:
            return False, f"Blocked command: {deny_base}"

        # Before the blocklist_only early return, so `$(eval ...)` is covered too.
        if base in _SHELL_BUILTIN_DENY:
            return False, f"Dangerous pattern ({base})"

        if base in self.blocklist or normalized in self.blocklist:
            return False, f"Blocked command: {base}"

        if blocklist_only:
            return True, "OK"

        # AFTER every deny check above, never before one. Naming a head in
        # security.projectTools exempts it from the ALLOWLIST and from nothing else: a
        # blocklisted head (`rm`) was already refused several lines up, so declaring it a
        # project tool cannot resurrect it.
        if self.project_tools and (self._is_project_tool(base)
                                   or self._is_project_tool(normalized)):
            return True, "OK"

        if self.safe_mode and base not in self.allowlist and normalized not in self.allowlist:
            return False, (
                f"Command not in allowlist: {base}. "
                "Add it to security.allowedCommands or disable security.safeMode."
            )

        return True, "OK"

    @classmethod
    def from_config(cls, config: dict) -> 'CommandValidator':
        """Create a validator from a ClaudeKit config dict.

        Reads the ``security`` section (``safeMode`` / ``allowedCommands`` /
        ``blockedCommands`` / ``projectTools``) — matching config.schema.json.
        """
        sec = config.get("security", {}) or {}
        # Default OFF since 2026-09-19: with the allowlist on, every `cd`, `sort`, `sed`
        # or `VAR=x cmd` the agent tried was a refused turn paid at full context (5 of
        # 17 Bash turns in one session). The denylist (rm -rf /, sudo, /etc writes,
        # fork bombs) still refuses. Set security.safeMode: true to restore the allowlist.
        safe_mode = sec.get("safeMode", False)
        allowed = set(sec.get("allowedCommands", []))
        blocked = set(sec.get("blockedCommands", []))
        # Heads that drive a device or a build sandbox (adb, emulator, gradle, ./gradlew,
        # xcrun): exempt from the allowlist and from the host-pattern scan, never from the
        # blocklist. Absent/empty -> None -> the validator behaves as it always did.
        project_tools = set(sec.get("projectTools", []))

        return cls(
            allowlist=(allowed | DEFAULT_ALLOWLIST) if allowed else None,
            blocklist=(blocked | BLOCKLIST) if blocked else None,
            safe_mode=safe_mode,
            project_tools=project_tools or None,
        )
