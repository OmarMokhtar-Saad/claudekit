#!/usr/bin/env python3
"""dod-stop-gate: block Stop once when code was edited and no passing verification followed.

Reads the main-session transcript (`transcript_path`) tail. "Edited code" is an assistant
Edit/Write/MultiEdit/NotebookEdit tool_use on a code-extension path, or a Bash call that
visibly writes one (redirect, tee, sed -i, cp/mv, inline script; named paths only); a "receipt" is a LATER
Bash test/lint run or a verifier/reviewer subagent call. Rules, after the last edit:
1. no receipt -> block; 2. the latest TEST receipt failed -> block, even if a later lint or
reviewer receipt passed; 3. the latest receipt of any kind failed -> block; 4. else allow
(a passing lint/verifier with no test run still satisfies the gate). A block happens once:
`stop_hook_active` allows the retry (a false value, incl. the string "false", does not count).

FAIL OPEN by design (deliberate deviation from hard rule 2, owner decision 1): any internal
error, unreadable transcript, deadline overrun, `stop_hook_active` or the `minimal` profile
exits 0, so a broken gate can never trap a session at Stop. Wired as a direct Stop entry in settings.json; see README.md.
"""
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dod_checks  # noqa: E402
import dod_cmd  # noqa: E402

# Tail window: a window can only LOSE an old edit (missed block, fail-open direction); it
# cannot invent one, since every receipt for an in-window edit is also in the window.
TAIL_BYTES = 8 * 1024 * 1024                                          # M6
DEADLINE_S = 5.0
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
AGENT_TOOLS = ("Agent", "Task")  # keep in sync with AGENT_TOOLS in dod_checks.py
VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")
CODE_EXT = (".py", ".sh", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".kt",
            ".swift", ".rb", ".c", ".cc", ".cpp", ".h", ".cs", ".gd", ".ipynb",
            ".php", ".kts", ".vue", ".svelte", ".dart", ".lua", ".scala", ".ex")
IGNORED_PARTS = ("/.claude/plans/", "/changelog.d/")
# Must equal delegation-report.py's TEST_RUN.pattern (pinned by a parity test).
TEST_RUN = re.compile(
    r"(^|[\s;&|(])("
    r"pytest|python3?\s+-m\s+pytest|tox|nox|jest|vitest|mocha|"
    r"(npm|pnpm|yarn|bun)\s+(run\s+)?t(est)?|go\s+test|cargo\s+test|"
    r"\S*gradlew\S*\s+(\S+\s+)*\S*test\S*|mvn\s+(\S+\s+)*test|"
    r"swift\s+test|xcodebuild\s+(\S+\s+)*test|"
    r"make\s+(test|tests|check)|(bundle\s+exec\s+)?rspec|phpunit|dotnet\s+test|"
    r"deno\s+test|ctest"
    r")\b")
LINT_RUN = re.compile(r"(^|[\s;&|(])(ruff\s+check|mypy|shellcheck|tsc|eslint)\b")
ADVISORY = ("dod-stop-gate: context at or above CK_CONTEXT_WARN; "
            "Stop block downgraded to advisory")


def read_tail(path, tail_bytes=TAIL_BYTES):
    """Last `tail_bytes` of `path` as lines; the leading fragment is dropped unparsed."""
    size = os.path.getsize(path)
    with open(path, "rb") as handle:
        if size > tail_bytes:
            handle.seek(size - tail_bytes)
        blob = handle.read(tail_bytes)
    lines = blob.decode("utf-8", errors="replace").split("\n")
    if size > tail_bytes and lines:
        # A fragment must never decide a block.
        lines = lines[1:]
    return lines


def _failed(block):
    """True when a tool_result block reports a failed run."""
    if block.get("is_error") is True:                                      # M4
        return True
    content = block.get("content")
    if isinstance(content, list):
        content = "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    text = content if isinstance(content, str) else ""
    if re.match(r"Exit code [1-9][0-9]*", text):                           # M5
        return True
    return False


_FALSE_WORDS = ("false", "0", "no", "off")


def _stop_active(payload):
    """True when a stop-hook-active key holds an active value ("false"/"0" do not count)."""
    for key in ("stop_hook_active", "stopHookActive"):
        value = payload.get(key)
        if not value:
            continue
        if isinstance(value, str) and value.strip().lower() in _FALSE_WORDS:
            continue
        return True
    return False


def _code_path(path):
    """`path` when it is a code file outside the ignored trees (relative paths included)."""
    if not isinstance(path, str) or not path.lower().endswith(CODE_EXT):
        return None
    if any(part in "/" + path for part in IGNORED_PARTS):
        return None
    return path


def _edit_path(name, tool_input):
    if name not in EDIT_TOOLS or not isinstance(tool_input, dict):
        return None
    return _code_path(tool_input.get("file_path") or tool_input.get("notebook_path"))


def _bash_edit_path(name, tool_input):
    """Last code path a Bash command visibly writes (sed -i, redirect, tee, cp...), or None."""
    if name != "Bash" or not isinstance(tool_input, dict):
        return None
    paths = [p for p in dod_cmd.shell_written_paths(tool_input.get("command")) if _code_path(p)]
    return paths[-1] if paths else None


def _receipt_kind(name, tool_input, test_cmds=(), writes=False):
    """Receipt class: test, lint, verifier, or None (test is checked before lint).

    `writes`: the command also writes a code file; heredoc bodies and quoted text are then
    data, so the write cannot verify itself (`echo "import mypy" > a.py`).
    """
    if not isinstance(tool_input, dict):
        return None
    if name == "Bash":
        command = tool_input.get("command")
        if not isinstance(command, str):
            return None
        if writes:
            command = dod_cmd.blank_quotes(dod_cmd.strip_heredocs(command))
        if dod_cmd.runs_tests(command, TEST_RUN, test_cmds):
            return "test"
        return "lint" if LINT_RUN.search(command) else None
    if name in AGENT_TOOLS and tool_input.get("subagent_type") in VERIFIER_AGENTS:
        return "verifier"
    return None


def _blocks(record):
    message = record.get("message") if isinstance(record, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _scan(lines, clock, start, test_cmds=()):
    """(edits, receipts, failed ids, events) in record order, or None on deadline overrun.

    Edits are (seq, path, id); receipts are (seq, id, kind); events (review/push/commit,
    see dod_checks) are (seq, kind, id).
    """
    edits, receipts, failed, seen, events = [], [], set(), set(), []
    for seq, line in enumerate(lines):
        if clock() - start > DEADLINE_S:
            return None
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            continue
        for block in _blocks(record):
            kind, ident = block.get("type"), block.get("id")
            if kind == "tool_use" and ident not in seen:
                seen.add(ident)
                name, tool_input = block.get("name"), block.get("input")
                path = _edit_path(name, tool_input)
                if path:
                    edits.append((seq, path, ident))
                else:
                    wp = _bash_edit_path(name, tool_input)
                    receipt = _receipt_kind(name, tool_input, test_cmds, bool(wp))
                    if wp:  # a failed receipt must not hide the edit that really happened
                        edits.append((seq, wp, None if receipt else ident))
                    if receipt:
                        receipts.append((seq + 0.5 if wp else seq, ident, receipt))
                    event = dod_checks.event_kind(name, tool_input)
                    if event:
                        events.append((seq + 0.5 if wp else seq, event, ident))
            elif kind == "tool_result" and _failed(block):
                failed.add(block.get("tool_use_id"))
    return edits, receipts, failed, events


def decide(payload, env, read_lines, context_hot, clock):
    """Pure verdict: (exit_code, stderr message).

    Reads `project.test_cmd` from the hooks dir config.json (dod_cmd, fail open: any
    problem means no configured command), so a project test command is a receipt.
    """
    if not isinstance(payload, dict):
        return 0, ""
    if _stop_active(payload):                                              # M1
        return 0, ""
    if env.get("ECC_HOOK_PROFILE") == "minimal":  # M2
        return 0, ""
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path:
        return 0, ""
    try:
        scanned = _scan(read_lines(path), clock, clock(), dod_cmd.configured_test_cmds())
    except Exception:
        return 0, ""
    if scanned is None or not scanned[0]:
        return 0, ""
    edits, receipts, failed, events = scanned
    edits = [e for e in edits if e[2] is None or e[2] not in failed]
    if not edits:
        return 0, ""
    last_edit = edits[-1][0]
    after = [r for r in receipts if r[0] > last_edit]                      # M3 (ordering)
    latest_failed = bool(after) and after[-1][1] in failed
    tests = [r for r in after if r[2] == "test"]
    test_failed = bool(tests) and tests[-1][1] in failed                   # M9, M10 (latest test)
    verify_msg = None
    if not after or latest_failed or test_failed:                          # M8 (block verdict)
        if test_failed:
            why = "the latest test run failed (a later lint or reviewer pass does not clear it)"
        elif after:
            why = "the last verification run failed"
        else:
            why = "no verification ran after the last edit"
        files = len({e[1] for e in edits})
        verify_msg = ("dod-stop-gate: code files were edited this session (%d files, last: %s) "
                      "and %s. Run the tests/lint, or say why not and stop again - this blocks "
                      "once." % (files, edits[-1][1], why))
    try:
        blocks, warns = dod_checks.evaluate(edits, events, failed, env,
                                            payload.get("session_id"), _load_reflection)
    except Exception:
        blocks, warns = [], []
    if verify_msg or blocks:
        if context_hot(path):                                              # M7
            return 0, ADVISORY + "".join("; " + f for f in blocks + warns)
    return _compose(verify_msg, blocks, warns)


def _compose(verify_msg, blocks, warns):
    """(exit_code, message) from the verification sentence and the new check findings."""
    tail = "\nAlso (warning): " + "; ".join(warns) if warns else ""
    if verify_msg:
        return 2, verify_msg + "".join("\n- " + b for b in blocks) + tail
    if blocks:
        return 2, ("dod-stop-gate: " + "; ".join(blocks)
                   + ". Fix it, or say why not and stop again - this blocks once." + tail)
    if warns:
        return 0, "dod-stop-gate (advisory): " + "; ".join(warns)
    return 0, ""


def _context_at_warn_line(path):
    """True when context is at/above CK_CONTEXT_WARN (G-010). Never raises."""
    try:
        script = Path(__file__).resolve().parent / "context-budget-gate.py"
        spec = importlib.util.spec_from_file_location("_ck_context_budget", script)
        if spec is None or spec.loader is None:
            return False
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        size = mod._context_size(path)
        return size is not None and size >= mod._threshold("CK_CONTEXT_WARN", mod.DEFAULT_WARN)
    except Exception:
        return False


def _load_reflection():
    """The sibling reflection.py module (learning check only), or None. Never raises."""
    try:
        script = Path(__file__).resolve().parent / "reflection.py"
        spec = importlib.util.spec_from_file_location("_ck_reflection", script)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_ck_reflection"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def main():
    try:
        payload = json.loads(sys.stdin.read())
        code, message = decide(payload, os.environ, read_tail, _context_at_warn_line,
                               time.monotonic)
        if message and code == 2:
            sys.stderr.write(message + "\n")
        elif message:  # exit-0 stderr is never shown; systemMessage on stdout is
            sys.stdout.write(json.dumps({"systemMessage": message}) + "\n")
        return code
    except Exception:
        return 0


if __name__ == "__main__":
    sys.exit(main())
