"""dod_cmd: command-text helpers for dod-stop-gate.py (imported by dod-stop-gate.py).

Pure functions. A test run is credited only when a shell segment's command word is the
runner (or the configured `project.test_cmd`), and not when the run is piped into another
command (the pipeline then reports the last command's exit status, not the runner's).
"""
import json
import re
import shlex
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


def command_words(command):
    """Each shell segment of `command` with wrappers stripped (quoted text is blanked)."""
    return [command_word_rest(seg) for seg, _ in _segments(command)]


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

# --- Bash writes to named files (A-F6) -------------------------------------------------
_HEREDOC = re.compile(r"(?<!<)<<-?\s*(['\"]?)(\w+)\1")
_WRITE_HINT = re.compile(r">|\btee\b|\bsed\b|\bperl\b|\bcp\b|\bmv\b|\binstall\b|\bln\b|"
                         r"\brsync\b|\bopen\(|write_")
_SEPARATORS = frozenset((";", "&&", "||", "|", "&", "|&", ";;", "(", ")", ";&"))
_WRAPPERS = frozenset(("sudo", "env", "command", "time", "nohup", "exec", "nice", "builtin"))
_COPY_CMDS = frozenset(("cp", "mv", "install", "ln", "rsync"))
_INLINE_FLAG = {"python": "-c", "node": "-e", "ruby": "-e", "perl": "-e"}
_OPEN_W = re.compile(r"open\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"][wa]")
_PATH_WRITE = re.compile(r"Path\(['\"]([^'\"]+)['\"]\)\.write_(?:text|bytes)\(")
_MAX_COMMAND = 20000


def strip_heredocs(command):
    """Command text without heredoc bodies (the `<<EOF` line stays, the body is data)."""
    out, delim = [], None
    for line in command.split("\n"):
        if delim is not None:
            if line.strip() == delim:
                delim = None
            continue
        out.append(line)
        match = _HEREDOC.search(line)
        if match:
            delim = match.group(2)
    return "\n".join(out)


def _tokens(text):
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def _tokenise(text):
    """Token list of the whole text, else per physical line; unparsable lines give nothing."""
    try:
        return _tokens(text.replace("\n", " ; "))
    except ValueError:  # silent-ok: falls back to per-line tokenising below
        pass
    out = []
    for line in text.split("\n"):
        try:
            out += _tokens(line) + [";"]
        except ValueError:
            out.append(";")
    return out


def _split_segments(tokens):
    segs, cur = [], []
    for tok in tokens:
        if tok in _SEPARATORS:
            segs.append(cur)
            cur = []
        else:
            cur.append(tok)
    segs.append(cur)
    return segs


def _redirects(seg):
    """(operands without redirections, written redirect targets) for one segment."""
    operands, targets, i = [], [], 0
    while i < len(seg):
        tok = seg[i]
        if set(tok) <= set("<>&|") and ("<" in tok or ">" in tok):
            target = seg[i + 1] if i + 1 < len(seg) else ""
            if operands and operands[-1].isdigit():
                operands.pop()  # fd number: 2>/dev/null
            if ">" in tok and not (tok.endswith("&") and (target.isdigit() or target == "-")):
                if target and not target.startswith("/dev/") and not target.startswith("&"):
                    targets.append(target)
            i += 2
            continue
        operands.append(tok)
        i += 1
    return operands, targets


def _command_word(operands):
    for idx, tok in enumerate(operands):
        if "=" in tok and tok.split("=")[0].replace("_", "a").isalnum() or tok in _WRAPPERS:
            continue
        return idx, tok.rsplit("/", 1)[-1]
    return None, ""


def _path_like(tok):
    return bool(tok) and not tok.startswith("-") and ("." in tok or "/" in tok)


def _inplace_targets(word, args):
    """sed -i / perl -i operands that look like paths, after the script argument."""
    if not any(a.startswith("--in-place") or (a.startswith("-") and not a.startswith("--")
                                              and "i" in a) for a in args):
        return []
    args = [a for a in args if a]
    rest, script, skip = [], False, False
    for a in args:
        if skip:
            skip, script = False, True
        elif a.startswith("-"):
            skip = a == "-e" or a == "-f" or (word == "perl" and not a.startswith("--")
                                              and a.endswith("e"))
        else:
            rest.append(a)
    if not script and rest:
        rest = rest[1:]  # first operand is the script
    return [a for a in rest if _path_like(a)]


def _segment_writes(seg):
    operands, targets = _redirects(seg)
    idx, word = _command_word(operands)
    if idx is None:
        return targets
    args = operands[idx + 1:]
    plain = [a for a in args if not a.startswith("-") and a]
    if word == "tee":
        targets += plain
    elif word in ("sed", "perl"):
        targets += _inplace_targets(word, args)
    elif word in _COPY_CMDS and len(plain) >= 2:
        targets.append(plain[-1])
    base = re.sub(r"[\d.]+$", "", word)
    flag = _INLINE_FLAG.get(base)
    if flag and flag in args and args.index(flag) + 1 < len(args):
        body = args[args.index(flag) + 1]
        targets += _OPEN_W.findall(body) + _PATH_WRITE.findall(body)
    return targets


def shell_written_paths(command):
    """Paths a Bash command visibly writes (named paths only; anything unparsable -> [])."""
    if not isinstance(command, str) or len(command) > _MAX_COMMAND:
        return []
    text = strip_heredocs(command)
    if not _WRITE_HINT.search(text):
        return []
    try:
        paths = []
        for seg in _split_segments(_tokenise(text)):
            paths += _segment_writes(seg)
        return paths
    except Exception:
        return []
