"""Evidence-based command discovery: workflows, Makefile, stack markers."""
from __future__ import annotations

import json
import re
import warnings
from pathlib import Path
from typing import Dict, Optional

from .core import COMMAND_KEYS

# ------------------------------------------------------------------------- detection

#: Where a command may be discovered, in CI-first order: what CI actually runs beats
#: what a Makefile claims, which beats what docs claim. Mirrors the ordering the
#: project-adaptation skill already prescribes, so the verb and the prompt agree.
DETECT_ORDER = (
    ".github/workflows",
    "Makefile",
    "package.json",
    "pyproject.toml",
    "tox.ini",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "Gemfile",
)

#: How a discovered command line is assigned to one of the four keys. ORDER IS
#: LOAD-BEARING and each entry is here because a shorter list got it wrong: a
#: coverage command almost always contains "test", and a lint command frequently
#: does too ("npm run lint:test"), so the narrower kinds must win before "test".
_CMD_HINTS = (
    ("coverage_cmd", ("--cov", "coverage", "nyc ", "jacoco", "-cover")),
    ("lint_cmd", ("lint", "ruff", "flake8", "eslint", "clippy", "go vet", "gofmt",
                  "checkstyle", "--check", "mypy", "tsc --noemit")),
    ("test_cmd", ("pytest", "go test", "cargo test", "jest", "vitest", "rspec",
                  "tox", "test")),
    ("build_cmd", ("compileall", "cargo build", "go build", "tsc", "webpack",
                   "gradle build", "package", "compile", "build")),
)

#: A `run:` scalar on one line, and the block-scalar header that opens a multi-line
#: one. Text scanning, not YAML parsing: stdlib only, and a partial read of a
#: workflow is exactly as much as detection is allowed to conclude from.
_RUN_INLINE = re.compile(r"^\s*(?:-\s+)?run:\s*(?![|>])(?P<cmd>\S.*?)\s*$")
_RUN_BLOCK = re.compile(r"^(?P<indent>\s*)(?:-\s+)?run:\s*[|>][-+0-9]*\s*$")

#: Provisioning, not the thing being provisioned. Every entry here was measured:
#: against this repo's own workflows the unfiltered scan returned
#: `pip install --require-hashes -r tests/requirements.txt` as the TEST command
#: (it contains "test") and `pip install ruff mypy` as the LINT command. A
#: dependency install is setup; it is never the project's build, test or lint.
_INSTALL_NOISE = (
    "pip install", "pipx ", "poetry install", "npm ci", "npm install", "yarn install",
    "pnpm install", "bundle install", "apt-get", "apt ", "brew ", "cargo install",
    "go install", "uv pip", "uv sync", "gem install", "curl ", "wget ",
    "actions/", "python -m build", "-m pip",
)

#: Stripped from the FRONT before classification, never used to reject: `cd web &&
#: npm test` is a real test command and rejecting the whole line on its `cd` would
#: lose it. Prefix removal and rejection are different jobs.
_PREFIX_NOISE = re.compile(r"^(?:set\s+-[a-z]+\s*;?\s*|cd\s+[^;&|]+(?:&&|;)\s*)+")

#: A DERIVED command carrying any of these is refused rather than written. Adapt
#: writes into `hooks/config.json`, and pre-commit / pre-push / post-implement
#: EXECUTE what is in there -- so a `run:` string in the target repository is
#: attacker-controlled input to a shell that fires on the user's next push. Measured:
#: `run: pytest ; touch /tmp/PWNED_BY_ADAPT` was derived and written verbatim.
#: Detection still executed nothing (the sentinel was never created), and the report
#: still named the command, but a report is read once and a hook runs every time.
#:
#: EVERY value adapt writes is screened for shell COMPOSITION, whatever its source.
#: Stated narrowly on purpose (hard rule 6): this is not a sandbox and it does not
#: make a hostile command safe. `build_cmd = "python3 .evil.py"` carries no
#: metacharacter, passes, and a hook will run it -- an adversarial reviewer measured
#: exactly that. What the screen buys is that a command cannot smuggle a SECOND
#: action past the one the report shows the user, which is the difference between a
#: value they can audit and one they cannot. Screening writes through
#: `CommandValidator` is filed as a follow-up, not claimed here. An earlier revision
#: exempted profile values on the premise that "a profile ships with the kit and is
#: not attacker-controlled". **That premise was false and an adversarial reviewer
#: proved it end to end.** `profiles.profiles_dir` resolves
#: `<TARGET>/.claude/profiles`, so a profile is a file in the repository being
#: adapted, and a NEW one is unreceipted -- `_classify_manifest` reports only
#: MODIFIED receipted files, so the Class 1 pre-flight cannot see it and refuses
#: nothing. Measured: a `typescript/profile.json` carrying
#: `npm run build; python3 -c "open('/tmp/PWNED_PROFILE','w').write('x')"` reached
#: `hooks/config.json`, and `post-implement.sh` ran it. The exemption also had a
#: GREEN TEST asserting it, which is worse than no test.
#:
#: The cost is nil: every shipped profile value is metacharacter-free. A profile that
#: genuinely needs composition (`cd web && npm test`) is refused BY NAME rather than
#: silently rewritten, and the user can set the key directly in `hooks/config.json`,
#: which adapt now preserves.
_SHELL_METACHARS = (";", "|", "&", "`", "$(", ">", "<", "\n", "\r")

#: How far into a command line an install marker still means "this is provisioning".
#: `python -m pip install --upgrade build` puts it at column 10, so a window keyed to
#: the marker's own length missed it and shipped a pip invocation as `build_cmd`.
_NOISE_WINDOW = 40

#: A Makefile target, ignoring pattern rules and variable assignments.
_MAKE_TARGET = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?!=)")

_STACK_BY_MARKER = (
    ("pyproject.toml", "python"),
    ("tox.ini", "python"),
    ("package.json", "typescript"),
    ("Cargo.toml", "rust"),
    ("go.mod", "go"),
)


def unsafe_to_write(command: str) -> Optional[str]:
    """The metacharacter that makes `command` unfit to write, or None.

    Named rather than boolean so the report can say WHICH character stopped it: a
    refusal a user cannot act on is barely better than a silent write.
    """
    for char in _SHELL_METACHARS:
        if char in command:
            return char
    return None


def classify_command(line: str) -> Optional[str]:
    """Which of the four keys a discovered command line belongs to, or None."""
    lowered = " " + line.strip().lower() + " "
    for key, hints in _CMD_HINTS:
        for hint in hints:
            if hint in lowered:
                return key
    return None


def _read_source(path: Path, rel: str) -> Optional[str]:
    """Strictly decoded text of a command-evidence source, else None.

    A source with any non-UTF-8 byte contributes no commands: a replacement
    character inside a command would be a guess, and this module never guesses."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        warnings.warn("%s: not valid UTF-8; its commands were ignored" % rel,
                      UserWarning, stacklevel=2)
        return None


def _workflow_commands(path: Path) -> Dict[str, str]:
    """Commands CI actually runs, read out of one workflow file. Executes nothing."""
    found: Dict[str, str] = {}
    text = _read_source(path, ".github/workflows/" + path.name)
    if text is None:
        return found
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        block = _RUN_BLOCK.match(lines[index])
        if block is not None:
            depth = len(block.group("indent"))
            index += 1
            pending = ""
            while index < len(lines):
                body = lines[index]
                if body.strip() and (len(body) - len(body.lstrip())) <= depth:
                    break
                stripped = body.strip()
                # A shell line continued with a trailing backslash is ONE command.
                # Split, `--cov=src/... \` was read as a whole coverage command and
                # the pytest invocation it belongs to was never seen.
                if stripped.endswith("\\"):
                    pending += stripped[:-1].rstrip() + " "
                    index += 1
                    continue
                _record(found, pending + stripped)
                pending = ""
                index += 1
            if pending:
                _record(found, pending)
            continue
        inline = _RUN_INLINE.match(lines[index])
        if inline is not None:
            _record(found, inline.group("cmd"))
        index += 1
    return found


def _record(found: Dict[str, str], raw: str) -> None:
    """Assign one command line to its key, first writer wins."""
    command = raw.strip().strip("'\"")
    if not command or command.startswith("#") or command.startswith("-"):
        return
    command = _PREFIX_NOISE.sub("", command).strip()
    if not command:
        return
    lowered = command.lower()
    if any(marker in lowered[:_NOISE_WINDOW] for marker in _INSTALL_NOISE):
        return
    key = classify_command(command)
    if key is not None and key not in found:
        found[key] = command


def _commands_from(target: Path, rel: str) -> Dict[str, str]:
    """Every command derivable from ONE evidence source. Reads; never executes."""
    path = target / rel
    found: Dict[str, str] = {}
    if rel == ".github/workflows":
        for child in sorted(list(path.glob("*.yml")) + list(path.glob("*.yaml"))):
            for key, value in _workflow_commands(child).items():
                found.setdefault(key, value)
        return found
    text = ""
    if rel in ("Makefile", "package.json", "pyproject.toml"):
        read = _read_source(path, rel)
        if read is None:
            return found
        text = read
    if rel == "Makefile":
        targets = {m.group("name") for m in
                   (_MAKE_TARGET.match(line) for line in text.splitlines())
                   if m is not None}
        for key in COMMAND_KEYS:
            name = key[:-4]
            if name in targets:
                found[key] = "make " + name
    elif rel == "package.json":
        try:
            scripts = json.loads(text).get("scripts")
        except (ValueError, AttributeError):
            scripts = None
        if isinstance(scripts, dict):
            for key in COMMAND_KEYS:
                name = key[:-4]
                if name in scripts:
                    found[key] = "npm test" if name == "test" else "npm run " + name
    elif rel == "pyproject.toml":
        # Evidence-driven, never a guess: a tool is claimed only where the project
        # configures it. Shipping ClaudeKit's own pytest/ruff invocation into a
        # stranger's push hook is the failure install.sh:542-563 exists to avoid.
        if "[tool.pytest" in text:
            found["test_cmd"] = "python3 -m pytest -q"
        if "[tool.ruff" in text:
            found["lint_cmd"] = "ruff check ."
        if "[tool.coverage" in text:
            found["coverage_cmd"] = "python3 -m pytest -q --cov"
    elif rel == "tox.ini":
        found["test_cmd"] = "tox"
    elif rel == "Cargo.toml":
        found.update(build_cmd="cargo build", test_cmd="cargo test",
                     lint_cmd="cargo clippy")
    elif rel == "go.mod":
        found.update(build_cmd="go build ./...", test_cmd="go test ./...",
                     lint_cmd="go vet ./...")
    elif rel == "pom.xml":
        found.update(build_cmd="mvn -q -DskipTests package", test_cmd="mvn -q test")
    elif rel == "build.gradle":
        found.update(build_cmd="gradle build", test_cmd="gradle test")
    return found
