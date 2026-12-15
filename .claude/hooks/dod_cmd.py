"""dod_cmd: command-text helpers for dod-stop-gate.py (imported by dod-stop-gate.py).

Pure functions. A test run is credited only when a shell segment's command word is the
runner (or the configured `project.test_cmd`), and not when the run is piped into another
command (the pipeline then reports the last command's exit status, not the runner's).
"""
import json
import re
from pathlib import Path

_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_REDIRECT = re.compile(r"\d*[<>]&\d*-?|&>>?")
_SPLIT = re.compile(r"(\|\||&&|\|&|;|\n|\||&)")
_ENV_ASSIGN = re.compile(r"^\w+=\S*\s+")
_PREFIX = re.compile(
    r"^(?:[({!]\s*|(?:sudo|time|nohup|exec|command|env|nice|caffeinate|npx|bunx)(?:\s+-\S+)*\s+|"
    r"uv\s+run\s+|poetry\s+run\s+|pipenv\s+run\s+|timeout\s+\S+\s+|arch\s+-\S+\s+|"
    r"(?:if|then|else|elif|while|until|do)\s+)")
_NO_OP_WORDS = ("echo", "printf", "true", ":", "exit", "cat", "test", "[")
_MIN_CONFIG_LEN = 8


def blank_quotes(command):
    """Command text with quoted spans emptied and redirects removed."""
    return _REDIRECT.sub(" ", _QUOTED.sub('""', command))


def _segments(command):
    parts = _SPLIT.split(blank_quotes(command))
    return [(parts[i], parts[i + 1] if i + 1 < len(parts) else "")
            for i in range(0, len(parts), 2)]


def command_word_rest(segment):
    """The segment with env assignments, wrappers and shell keywords stripped."""
    rest = segment.strip()
    while True:
        stripped = _ENV_ASSIGN.sub("", rest, count=1) or rest
        stripped = _PREFIX.sub("", stripped, count=1).lstrip()
        if stripped == rest:
            return rest
        rest = stripped


def _is_configured(rest, test_cmds):
    norm = " ".join(rest.split())
    return any(norm == cmd or norm.startswith(cmd + " ") for cmd in test_cmds)


def runs_tests(command, test_run, test_cmds=()):
    """True when a non-piped segment starts with a test runner or configured command."""
    piped = ("|", "|&")
    pipefail = "pipefail" in command
    for segment, sep in _segments(command):
        if sep in piped and not pipefail:
            continue
        rest = command_word_rest(segment)
        if test_run.match(rest) or _is_configured(rest, test_cmds):
            return True
    return False


def configured_test_cmds(config_dir=None):
    """`project.test_cmd` from config.json as a comparable text, or () (fail open)."""
    try:
        path = Path(config_dir or Path(__file__).resolve().parent) / "config.json"
        if path.is_symlink():
            return ()
        value = json.loads(path.read_text(encoding="utf-8"))["project"]["test_cmd"]
        if not isinstance(value, str):
            return ()
        text = " ".join(blank_quotes(value.split("{files}")[0]).split())
        if len(text) < _MIN_CONFIG_LEN or text.split()[0] in _NO_OP_WORDS:
            return ()
        return (text,)
    except Exception:
        return ()
