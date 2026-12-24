#!/usr/bin/env python3
"""ClaudeKit CLI — manage your ClaudeKit installation."""

import argparse
import contextlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

# When run as a raw script from a checkout (``python3 src/claudekit/cli/main.py``)
# rather than via the installed console script, the ``src`` root isn't on
# sys.path, so ``import claudekit.*`` would fail. Add it so sibling subpackages
# (e.g. claudekit.security) import cleanly in both modes.
if __package__ in (None, ""):
    _SRC_ROOT = Path(__file__).resolve().parents[2]
    if str(_SRC_ROOT) not in sys.path:
        sys.path.insert(0, str(_SRC_ROOT))


def _resolve_version() -> str:
    """Single source of truth, resolved in claudekit._version: source tree, then metadata.

    Imported inside the function, not at module scope, because the sys.path repair
    above must run first for the raw-script mode (`python3 src/claudekit/cli/main.py`)
    -- a module-level import here would also trip ruff E402.

    This used to prefer `metadata.version()` and fall back to a hand-bumped literal,
    which failed in both directions: the literal sat at 2.1.0 through the 3.0.0
    release, and on an EDITABLE install the metadata is frozen at install time, so
    after a version bump the CLI reported the old version while `install.sh` stamped
    the new one into every manifest -- and `ck doctor` called freshly installed
    projects DRIFTED. See claudekit/_version.py for the precedence and its failure
    modes.
    """
    try:
        from claudekit._version import resolve_version
    except ImportError:
        # Nothing above claudekit on sys.path (an oddly copied single file). Metadata
        # is then the only source; "unknown" over a fabricated number.
        try:
            # Must equal `_version.DIST_NAME`; it cannot be imported here, because
            # reaching this branch means that import already failed. Pinned by
            # tests/test_version_precedence.py::TestTheDistributionNameIsOneString.
            return metadata.version("claudekit-agents")
        except metadata.PackageNotFoundError:
            return "unknown"
    return resolve_version()


__version__ = _resolve_version()


class _VersionAction(argparse.Action):
    """`--version` with the commit sha, computed only when asked for."""

    def __init__(self, option_strings, dest=argparse.SUPPRESS,
                 default=argparse.SUPPRESS,
                 help="show program's version number and exit"):
        super().__init__(option_strings=option_strings, dest=dest,
                         default=default, nargs=0, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        try:
            from claudekit._version import version_with_sha
        except ImportError:  # same single-file case as _resolve_version
            text = __version__
        else:
            text = version_with_sha()
        print(f"claudekit {text}")
        parser.exit(0)

# BEGIN GENERATED:counts - owned by scripts/gen-docs.py; never hand-edit.
# Regenerate with: python3 scripts/gen-docs.py
EXPECTED_AGENTS = 24
EXPECTED_COMMANDS = 55
EXPECTED_SKILLS = 77
# END GENERATED:counts

# Colors
def _colour_enabled() -> bool:
    """Whether to emit ANSI at all, in the conventional precedence.

    Unconditional colour was a real defect, not a style question: every `ck`
    command wrote escape codes into pipes, files and CI logs, where nothing
    renders them. `FORCE_COLOR` wins because a caller that deliberately pipes
    `ck` into a pager or a colour-aware CI viewer must be able to ask for them
    back; `NO_COLOR` (any value, per no-color.org) beats the tty check because it
    is an explicit refusal.
    """
    if os.environ.get("FORCE_COLOR") or os.environ.get("CLICOLOR_FORCE"):
        return True
    if os.environ.get("NO_COLOR") is not None:
        return False
    try:
        return bool(sys.stdout.isatty())
    except (AttributeError, ValueError):
        # A replaced or closed stdout (pytest capture, a wedged pipe) is not a
        # terminal, and must not raise out of module import.
        return False


_COLOUR = _colour_enabled()

# How long doctor waits for a `--version` probe. Generous for a binary that is
# working and short enough that a wedged one does not hang the command people run
# when something is already broken.
#
# Known limit, measured rather than assumed: `subprocess.run(timeout=)` kills the
# process it spawned, but not a GRANDCHILD that inherited the stdout pipe -- and
# `communicate()` then blocks until that grandchild exits. So a `bash` that forks
# and returns can still outlast this timeout. Closing that needs
# `start_new_session=True` plus a process-group kill, i.e. a Popen rewrite of both
# probes; filed rather than folded into this fix.
PROBE_TIMEOUT = 5


class C:
    RED = '\033[0;31m' if _COLOUR else ''
    GREEN = '\033[0;32m' if _COLOUR else ''
    YELLOW = '\033[1;33m' if _COLOUR else ''
    BLUE = '\033[0;34m' if _COLOUR else ''
    CYAN = '\033[0;36m' if _COLOUR else ''
    BOLD = '\033[1m' if _COLOUR else ''
    NC = '\033[0m' if _COLOUR else ''

def info(msg): print(f"{C.BLUE}[*]{C.NC} {msg}")
def ok(msg): print(f"{C.GREEN}[✓]{C.NC} {msg}")
def warn(msg): print(f"{C.YELLOW}[!]{C.NC} {msg}")
# "not applicable to this install" - neither a pass nor a problem. Without it,
# a mode-aware check has to fake a PASS, inflating the passed count.
def skip(msg): print(f"{C.CYAN}[-]{C.NC} {msg}")
def err(msg): print(f"{C.RED}[✗]{C.NC} {msg}", file=sys.stderr)


def find_claudekit_root():
    """Find the ClaudeKit source directory.

    Resolution order: ``$CLAUDEKIT_HOME`` (if it points at a real install),
    then the repo containing this file, then common home-directory locations.
    """
    # Explicit override wins.
    env_home = os.environ.get("CLAUDEKIT_HOME")
    if env_home:
        p = Path(env_home).expanduser()
        if (p / ".claude" / "agents").exists():
            return p
    # Walk up from this file looking for the repo/install root. Robust to the
    # src-layout nesting depth (src/claudekit/cli/main.py -> repo root).
    for parent in Path(__file__).resolve().parents:
        if (parent / ".claude" / "agents").exists():
            return parent
    # Assets bundled into the wheel land under <prefix>/share/claudekit.
    for base in {sys.prefix, getattr(sys, "base_prefix", sys.prefix)}:
        cand = Path(base) / "share" / "claudekit"
        if (cand / ".claude" / "agents").exists():
            return cand
    # Check common locations
    for path in [Path.home() / "claudekit", Path.home() / ".claudekit"]:
        if (path / ".claude" / "agents").exists():
            return path
    return None


def cmd_init(args):
    """Initialize ClaudeKit in a project."""
    target = Path(args.target or ".").resolve()
    if not target.is_dir():
        err(f"Directory does not exist: {target}")
        return 1

    root = find_claudekit_root()
    if root is None:
        err("Cannot find ClaudeKit source. Set CLAUDEKIT_HOME or run from the repo.")
        return 1

    install_script = root / "install.sh"
    if not install_script.exists():
        err(f"install.sh not found at {install_script}")
        return 1

    cmd = ["bash", str(install_script), str(target)]
    if args.mode:
        cmd.append(f"--{args.mode}")
    if args.language:
        cmd.extend(["--language", args.language])
    if args.force:
        cmd.append("--force")
    if getattr(args, "yes", False):
        cmd.append("--yes")

    result = subprocess.run(cmd)
    if result.returncode == 0:
        _reapply_skill_profile(target)
    return result.returncode


def _reapply_skill_profile(target):
    """Re-converge `skillOverrides` after an install, from the project-owned profile.

    install.sh preserves settings.local.json, so this is normally a no-op; it matters
    when the profile changed, or a kit update added an agent that now preloads a
    disabled skill (the refusal then surfaces here and in `ck doctor`). Never fails the
    install.
    """
    if not (Path(target) / ".claude" / "skills-profile.json").is_file():
        return
    from claudekit import skill_fit, skill_roles
    # Roles first: once written, a preloaded skill is protected, so a profile that both
    # binds and disables one is refused by the disabled pass below as well.
    try:
        roles = skill_roles.apply(Path(target))
        bound = sum(len(names) for names in roles["preloads"].values())
        if bound or roles["written"]:
            ok(f"Skill roles re-applied: {bound} role skill preload(s) across "
               f"{len(roles['preloads'])} agent(s)")
        for agent in roles["not_restamped"]:
            warn(f"  {agent}.md was edited locally; its install receipt was not re-stamped")
    except skill_fit.SkillFitError as exc:
        warn(f"Skill roles not re-applied: {exc}")
    try:
        result = skill_fit.apply(Path(target))
    except skill_fit.SkillFitError as exc:
        warn(f"Skills profile not re-applied: {exc}")
        return
    ok(f"Skills profile re-applied: {len(result['hidden'])} skill(s) hidden via "
       f"skillOverrides (~{result['tokens_saved']} always-on tokens saved)")
    for name in result["kept_user_set"]:
        warn(f"  kept your own skillOverrides entry for {name}")


# Hook references in settings.json that must resolve to an installed file.
# Deliberately conservative: a token we cannot prove is a script is IGNORED,
# never required. Failing closed on an unprovable name would make `ck doctor`
# fail for everyone -- strictly worse than the delivery bug this guards.
_HOOK_REF_RE = re.compile(r"\.claude/hooks/([A-Za-z0-9._-]+)")
# Read-only diagnostic for a settings.json that parses but is wrong-typed: prints the
# offending types and exits 1 (it never claims a repair).
_SETTINGS_TYPE_PROBE = (
    "import json,sys,pathlib; "
    "d=json.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')); "
    "print('top level:', type(d).__name__); "
    "print('hooks:', type(d.get('hooks')).__name__ if isinstance(d, dict) else 'n/a'); "
    "sys.exit(1)"
)
_FORCE_HINT = (" (ck update --force restores the shipped file after a backup; "
               "local allowlist edits are lost)")
_HOOK_DENY_NAMES = {"compact-counter.txt", "settings.local.json"}
_HOOK_DENY_SUFFIXES = (".log", ".pyc", ".orig", ".rej", ".swp", "~")
_HOOK_SCRIPT_SUFFIXES = (".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".ts", ".rb", ".pl")
_HOOK_INTERP_RE = re.compile(
    r"(?:^|[\s\"'`;|&(])(?:python3|python|bash|sh|zsh|node|ruby|perl)\s+"
    r"(?:-[A-Za-z-]+\s+)*[\\\"'$]*[^\s\"'`;|&()]*$"
)


def _required_hook_scripts(text):
    """Names under .claude/hooks/ that ``text`` wires as executable scripts.

    A token counts only if it carries a known script extension or is directly
    preceded by an interpreter invocation; runtime-state names are subtracted.
    Hooks wired by absolute or ``~/`` paths are invisible here by design.
    """
    names = set()
    for match in _HOOK_REF_RE.finditer(text):
        name = match.group(1)
        if name in _HOOK_DENY_NAMES or name.endswith(_HOOK_DENY_SUFFIXES):
            continue
        prefix = text[max(0, match.start() - 80):match.start()]
        if name.endswith(_HOOK_SCRIPT_SUFFIXES) or _HOOK_INTERP_RE.search(prefix):
            names.add(name)
    return names


# A helper INVOKED BY PATH by a shell hook is invisible to _required_hook_scripts:
# nothing in settings.json mentions it. The `$SCRIPT_DIR/` form is the discriminator
# and it is load-bearing -- a hook that only PRINTS a `python3 .claude/operations/...`
# remediation message must not be matched, or every healthy install would fail.
_HOOK_INVOKE_RE = re.compile(
    r"^[^#\n]*\bpython3?\b[^\n]*?\$(?:SCRIPT_DIR|HOOK_DIR)/"
    r"([A-Za-z0-9_][A-Za-z0-9_.-]*\.py)",
    re.M,
)


def _invoked_sibling_scripts(hooks_dir):
    """Names of `.py` helpers that a shell hook in ``hooks_dir`` invokes by path.

    Derived from the installed hook files themselves -- the same structural approach
    as `scripts/gen-docs.py:_is_helper_module` -- so a new helper needs no edit here
    and this cannot rot into a stale hard-coded name list.
    """
    names = set()
    for shell_hook in sorted(hooks_dir.glob("*.sh")):
        try:
            text = shell_hook.read_text(errors="replace")
        except OSError:
            continue
        names.update(m.group(1) for m in _HOOK_INVOKE_RE.finditer(text))
    return names


def _check_config_schema(data, check):
    """Apply the shipped `config.schema.json` to `.claude/hooks/config.json`.

    The schema shipped for weeks without a single executable applying it, so the
    config drifted out of conformance unnoticed. It is wired here rather than in a
    hook so it runs wherever `ck doctor` runs. `jsonschema` is an optional extra
    (`pip install 'claudekit-agents[validation]'`) because the runtime is dependency-free;
    when it is absent the check degrades to a warning instead of silently passing.
    """
    root = find_claudekit_root()
    schema_path = (root / "config.schema.json") if root else None
    label = "Hooks config.json matches config.schema.json"
    if schema_path is None or not schema_path.is_file():
        check(label, "warn", "config.schema.json not found in the ClaudeKit install")
        return
    try:
        import jsonschema
    except ImportError:
        check(label, "warn",
              "jsonschema not installed - run: pip install 'claudekit-agents[validation]'",
              fix_cmd="pip install 'claudekit-agents[validation]'")
        return
    try:
        schema = json.loads(schema_path.read_text())
    except json.JSONDecodeError as e:
        check(label, False, f"config.schema.json is invalid JSON: {e}")
        return
    errors = sorted(jsonschema.Draft7Validator(schema).iter_errors(data),
                    key=lambda e: list(e.path))
    if errors:
        detail = "; ".join(f"{'/'.join(str(x) for x in e.path) or '<root>'}: {e.message}"
                           for e in errors[:3])
        check(label, False, f"{len(errors)} schema violation(s): {detail}")
    else:
        check(label, True)


def _readiness_score(passed, warned, failed):
    """Grade an install 0-100 from doctor's own tallies.

    Skipped checks are NOT passed in and never reach the denominator: a check
    that does not apply to this install (see cmd_doctor.check) must neither
    inflate the score nor depress it. A warning is half credit -- a real
    deficiency that is nonetheless not a broken install, so it has to move the
    number without zeroing it.

    Absolute, therefore NOT comparable across install modes. Because skips leave the
    denominator, a --minimal install can score higher than the --full install that is a
    strict superset of it -- measured at 100 (13 applicable) against 95 (29 applicable),
    because --minimal drops the checks capable of warning while --full keeps its three
    by-design blank-command warnings. cmd_doctor prints the applicable count next to the
    score and docs/cli.md says a --min-score floor is a per-mode floor. Do NOT "fix" the
    asymmetry by skipping the blank-command checks: they are the only thing that asks
    the user to configure build/test/lint, and install.sh closes by calling that
    deliberate.
    """
    total = passed + warned + failed
    if total == 0:
        return 100
    return round(100 * (passed + 0.5 * warned) / total)


def _stale_alias_references(claude_dir, old_name, own_path):
    """Files under .claude/ that still name a removed asset, excluding its replacement.

    Factored out rather than written twice: review caught the agent-alias scan being a
    verbatim copy of the skill-alias scan, which means a later fix to one (symlinks,
    an excluded directory, an encoding case) silently would not reach the other. The
    `own_path` exemption is exactly one file wide -- the asset that REPLACED the removed
    one is allowed to say what it absorbed, because a merge that cannot say what it
    merged is a merge nobody can audit. Anything wider and the scan stops meaning
    anything.
    """
    stale = []
    # A skill is its directory: SKILL.md plus the on-demand `references/*.md` it links.
    # The seam prose ("merged from X") moves into references/ with its section, so the
    # replacement's own references/ is the same asset -- and still nothing wider.
    own_refs = (own_path.parent / "references"
                if own_path is not None and own_path.name == "SKILL.md" else None)
    for sub in ("agents", "commands", "skills"):
        base = claude_dir / sub
        if not base.is_dir():
            continue
        for path in base.rglob("*.md"):
            if path == own_path or (own_refs is not None and path.parent == own_refs):
                continue
            # A COMMAND may legitimately keep the name of a merged-away AGENT: task 008
            # batch 3 cluster 4 merged the `doc-updater` agent away while `/doc-updater`
            # the command survives, routing to the merged agent in update mode. Two
            # exemptions, each exactly one shape wide: the command file of the same name,
            # and `/<name>` occurrences, which reference a command and never an agent.
            if path.parent.name == "commands" and path.stem == old_name:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if text.replace("/" + old_name, "").find(old_name) != -1:
                stale.append(path.relative_to(claude_dir))
    return stale


def _stale_reference_summary(stale):
    """The `a, b, c (+N more)` tail both alias scans print."""
    shown = ", ".join(str(p) for p in sorted(stale)[:5])
    more = f" (+{len(stale) - 5} more)" if len(stale) > 5 else ""
    return f"{shown}{more}"


def _parse_semver(text):
    """(major, minor, patch) from a version string, or None if it is not one.

    Defensive on purpose, and stdlib-only (no packaging/pkg_resources). The
    manifest is unsigned, hand-editable JSON, so `version` can hold anything at
    all. None means UNKNOWN - never "equal" - so an unreadable version can only
    ever produce a skip, never a silent all-clear and never a traceback out of
    doctor. Pre-release and build suffixes (1.2.3rc1, 1.2.3+meta) are unknown
    rather than guessed: this kit has never shipped one, and inventing an
    ordering for them would be a comparison nobody reviewed.
    """
    parts = str(text).split(".")
    if len(parts) != 3:
        return None
    try:
        return tuple(int(part) for part in parts)
    except ValueError:
        return None


#: Platform-selected install command for the shellcheck warning. A hint naming both
#: package managers is prose; a fix_cmd must be one runnable command or nothing.
_SHELLCHECK_INSTALL = {
    "darwin": "brew install shellcheck",
    "linux": "apt-get install shellcheck",
}


def _doctor_verdict(rc: int, tally: dict) -> str:
    """The closing line a reader can act on: state, count, and the next step.

    The step is an explicit `fix_cmd` a check site declared -- never text scraped from
    hint prose -- taken from the first failing check, else the first warning. A check
    with no single unconditional command points at its detail line instead.
    """
    applicable = tally.get("applicable", 0)
    failed, warned = tally.get("failed", 0), tally.get("warned", 0)

    def step(key, marker):
        cmd = tally.get(key)
        return f"run `{cmd}`" if cmd else f"fix the first {marker} line above"

    if failed:
        return f"FAIL {failed}/{applicable} failed — next: {step('first_fail_cmd', '[✗]')}"
    if tally.get("below_min_score") is not None:
        nxt = (step("first_warn_cmd", "[!]") if warned
               else "lower --min-score (100 is the maximum)")
        return (f"FAIL score {tally.get('score')}/100 below --min-score "
                f"{tally['below_min_score']} — next: {nxt}")
    if warned:
        state = "FAIL" if rc else "WARN"
        return f"{state} {warned}/{applicable} warned — next: {step('first_warn_cmd', '[!]')}"
    return f"PASS {tally.get('passed', 0)}/{applicable} passed — next: nothing"


def cmd_doctor(args) -> int:
    """Run health checks; the detail streams live, the verdict line closes the run.

    Nothing is buffered: every existing line prints as its check runs, on the same
    stream, and the exit code is `_doctor_checks`'s own. The verdict is the only new
    line and it is the LAST line of stdout.
    """
    root = os.path.abspath(getattr(args, "path", ".") or ".")
    as_json = bool(getattr(args, "json", False))
    if not os.path.isdir(root):
        if as_json:
            from claudekit.cli import doctor_report
            print(json.dumps(doctor_report.error_report(
                f"Not a directory: {root}", version=__version__, root=root),
                             indent=2, sort_keys=True))
        else:
            print(f"{C.RED}[x]{C.NC} Not a directory: {root}", file=sys.stderr)
        return 1
    if as_json:
        return _doctor_json(args, root)
    tally: dict = {}
    # Every check is written against the cwd; running them from PATH keeps them all
    # honest at once instead of threading a root through each one.
    prev = os.getcwd()
    os.chdir(root)
    try:
        rc = _doctor_checks(args, tally)
    finally:
        os.chdir(prev)
    print(_doctor_verdict(rc, tally))
    return rc


def _doctor_json(args, root: str) -> int:
    """`doctor --json`: run the same checks, capture every human line into `log`."""
    from claudekit.cli import doctor_report
    tally: dict = {}
    buf = io.StringIO()
    prev = os.getcwd()
    os.chdir(root)
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = _doctor_checks(args, tally)
    except Exception as exc:  # noqa: BLE001 - JSON mode reports, never a traceback
        print(json.dumps(doctor_report.error_report(
            f"doctor failed: {exc}", buf.getvalue().splitlines(),
            version=__version__, root=root),
            indent=2, sort_keys=True))
        return 1
    finally:
        os.chdir(prev)
    report = doctor_report.build_report(
        tally.get("records", []), tally, root, __version__,
        getattr(args, "strict", False), getattr(args, "min_score", None), rc,
        _doctor_verdict(rc, tally), buf.getvalue().splitlines())
    print(json.dumps(report, indent=2, sort_keys=True))
    return rc


def _hooks_can_import_claudekit(root, python="python3"):
    """Return ``(ok, detail)``: can a hook's python3 import the event log?

    Mirrors the import in ``.claude/hooks/lib.sh`` (``ck_emit_hook_decision``):
    ``<root>/src`` is put on ``sys.path`` first, then the installed package is tried.
    """
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from claudekit.enforcement import eventlog")
    try:
        proc = subprocess.run([python, "-c", code, str(Path(root) / "src")],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if proc.returncode == 0:
        return True, ""
    lines = (proc.stderr or "").strip().splitlines()
    return False, lines[-1] if lines else f"exit {proc.returncode}"


def _check_queue_events(check) -> None:
    """The doctor row for the opt-in queue-events hook; run from the project root."""
    from claudekit.cli.doctor_queue import queue_events_check
    from claudekit.queue import config, session_start, workid

    project = Path.cwd()
    env = os.environ.get("CLAUDEKIT_QUEUE_CONFIG")
    try:
        trunk = config.load(Path(env) if env else None).trunk
    except config.ConfigError:
        trunk = {}
    # No git call on a machine with no queue repo.
    repo = workid.repo_name(project, session_start.default_git_remote) if trunk else None
    user_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    files = [Path(".claude/settings.json"), Path(".claude/settings.local.json"),
             Path(user_dir) / "settings.json"]
    script = project / "scripts" / "queue-register-hooks.py"
    cond, detail, fix_cmd = queue_events_check(project, files, repo, trunk, script.is_file())
    check("queue-events hook", cond, detail, fix_cmd=fix_cmd)


def _doctor_checks(args, tally):
    """Run health checks on the current ClaudeKit installation."""
    print(f"\n{C.CYAN}ClaudeKit Doctor v{__version__}{C.NC}\n")

    checks_passed = 0
    checks_failed = 0
    checks_warned = 0
    checks_skipped = 0

    def check(name, condition, fix_hint="", fix_cmd=None):
        """True=pass, "skip"=not applicable to this install, "warn", else fail.

        "skip" is counted separately on purpose: it must not inflate the passed
        count (a minimal install is not as healthy as a full one) and it must not
        fail --strict (the absence it reports is by design).
        """
        nonlocal checks_passed, checks_failed, checks_warned, checks_skipped
        kind = condition if (condition is True or condition in ("skip", "warn")) else False
        tally.setdefault("records", []).append(
            {"name": name, "condition": kind, "detail": fix_hint, "fix_cmd": fix_cmd})
        if condition is True:
            ok(name)
            checks_passed += 1
        elif condition == "skip":
            skip(f"{name} — {fix_hint}" if fix_hint else name)
            checks_skipped += 1
        elif condition == "warn":
            warn(f"{name} — {fix_hint}")
            checks_warned += 1
            tally.setdefault("first_warn_cmd", fix_cmd)
        else:
            err(f"{name} — {fix_hint}")
            checks_failed += 1
            tally.setdefault("first_fail_cmd", fix_cmd)

    # Python version
    py_ver = sys.version_info
    check(f"Python {py_ver.major}.{py_ver.minor}.{py_ver.micro}",
          py_ver >= (3, 8),
          "Python 3.8+ required")

    # Bash version
    try:
        result = subprocess.run(["bash", "--version"], capture_output=True, text=True,
                                timeout=PROBE_TIMEOUT)
        bash_ver = result.stdout.split("\n")[0]
        check(f"Bash available: {bash_ver[:60]}", True)
    except FileNotFoundError:
        check("Bash available", False, "Bash 4.0+ required")
    except subprocess.TimeoutExpired:
        # Distinct from absence on purpose: a bash that exists but will not answer
        # `--version` is a broken PATH entry or a hung filesystem, not a missing
        # dependency, and doctor must say which.
        check("Bash available", False,
              f"`bash --version` did not respond within {PROBE_TIMEOUT}s")

    # Shell-lint tooling (used by the repo's own DoD gate, not installed by default)
    shellcheck_path = shutil.which("shellcheck")
    check("shellcheck available", True if shellcheck_path else "warn",
          "not on PATH — install with `brew install shellcheck` (macOS) or "
          "`apt-get install shellcheck` (Linux) to run the shell-lint DoD gate "
          "locally; CI runs it regardless",
          fix_cmd=_SHELLCHECK_INSTALL.get(sys.platform))

    # delegation-report.py prices sessions from capability_tiers[*].usd_per_mtok; a tier
    # without one is reported as tokens only, so its share of the bill goes missing.
    policy_path = Path(".claude") / "model-policy.json"
    if policy_path.is_file():
        try:
            tiers = json.loads(policy_path.read_text(encoding="utf-8")).get(
                "capability_tiers") or {}
        except (OSError, ValueError, AttributeError):
            tiers = {}
        unpriced = sorted(name for name, spec in tiers.items()
                          if not isinstance(spec, dict)
                          or not isinstance(spec.get("usd_per_mtok"), dict))
        check("capability tiers priced", "warn" if unpriced else True,
              "no usd_per_mtok on %s in .claude/model-policy.json — the delegation "
              "report shows those tiers as unpriced" % ", ".join(unpriced))

    # Git
    try:
        result = subprocess.run(["git", "--version"], capture_output=True, text=True,
                                timeout=PROBE_TIMEOUT)
        check(f"Git: {result.stdout.strip()}", True)
    except FileNotFoundError:
        check("Git available", False, "Git 2.0+ required")
    except subprocess.TimeoutExpired:
        check("Git available", False,
              f"`git --version` did not respond within {PROBE_TIMEOUT}s")

    # .claude directory
    claude_dir = Path(".claude")
    check(".claude/ directory exists", claude_dir.is_dir(),
          "Run: claudekit init", fix_cmd="ck init")
    # `ck update` writes <file>.kit-new beside a kept file whose kit changes conflict.
    _kit_new = sorted(str(p.relative_to(claude_dir)) for p in claude_dir.rglob("*.kit-new")
                      if "runtime" not in p.relative_to(claude_dir).parts) \
        if claude_dir.is_dir() else []
    if _kit_new:
        check(f"Unmerged kit updates: {len(_kit_new)} .kit-new file(s)", "warn",
              "merge each into the file beside it, then delete it: "
              + ", ".join(_kit_new[:5]) + (" ..." if len(_kit_new) > 5 else ""))

    if claude_dir.is_dir():
        # A `--minimal` install ships "agents, commands, and operations only", so no
        # skills, no hooks and no settings.json is the DESIGNED state there. Excusing
        # those absences takes two facts, both required:
        #   1. the manifest says mode == minimal, and
        #   2. the manifest's own file RECORD lists no skills, hooks or settings.json
        #      - i.e. this install never delivered them.
        # (2) is checked against the record, not the working tree, and that choice is
        # load-bearing in both directions. .claudekit-manifest.json is unsigned,
        # hand-editable JSON: flipping `mode` from full to minimal leaves `files` still
        # listing every skill and hook the full install recorded, so a half-delivered
        # full install stays red (the "shipped settings.json but not the hooks it
        # references" bug class). Conversely a user's OWN skill or hook dropped into a
        # minimal install does not revoke the excuse - it was never kit-managed.
        # An ejected install has no manifest, but the eject record preserves both
        # facts verbatim - `mode` and the same `files` map - so the excuse has to
        # survive the ejection. Without this fallback, ejecting a --minimal
        # install turns every excused absence into a hard FAILURE in the very run
        # that reports the ejection as healthy by design.
        _manifest = _load_manifest(".")
        if _manifest is None:
            _manifest = _load_eject_record(".")
        _manifest = _manifest or {}
        _kit_optional = [rel for rel in (_manifest.get("files") or {})
                         if rel == "settings.json"
                         or rel.startswith(("skills/", "hooks/"))]
        minimal_install = _manifest.get("mode") == "minimal" and not _kit_optional

        # Agents
        agents = list((claude_dir / "agents").glob("*.md")) if (claude_dir / "agents").is_dir() else []
        agent_count = len([a for a in agents if a.name not in ("HANDOFF_PROTOCOL.md", "QUICK_START.md")])
        # An agent the project parked (manifest `parked`, or a file in agents-unused/)
        # or removed (manifest `removed`) is a decision install.sh now honours, not a
        # missing file: it counts toward the expected set. Measured 2026-09-22 on
        # qa-agents: a dozen parked agents made every doctor run fail this check.
        _parked_agents = {rel for key in ("parked", "removed")
                          for rel in (_manifest.get(key) or [])
                          if isinstance(rel, str) and rel.startswith("agents/")
                          and rel.count("/") == 1}
        _unused_dir = claude_dir / "agents-unused"
        if _unused_dir.is_dir():
            _parked_agents |= {"agents/" + a.name for a in _unused_dir.glob("*.md")}
        _parked_agents -= {"agents/" + a.name for a in agents}
        parked_count = len(_parked_agents)
        label = f"Agents installed: {agent_count}"
        if parked_count:
            label += f" (+{parked_count} parked)"
        check(label,
              agent_count + parked_count >= EXPECTED_AGENTS,
              f"Expected ≥{EXPECTED_AGENTS} agents, found {agent_count}"
              + (f" installed + {parked_count} parked" if parked_count else ""))

        # Commands
        commands = list((claude_dir / "commands").glob("*.md")) if (claude_dir / "commands").is_dir() else []
        check(f"Commands installed: {len(commands)}",
              len(commands) >= EXPECTED_COMMANDS,
              f"Expected ≥{EXPECTED_COMMANDS} commands, found {len(commands)}")

        # Skills
        skills_dir = claude_dir / "skills"
        skill_dirs = ([d for d in skills_dir.iterdir()
                       if d.is_dir() and (d / "SKILL.md").exists()]
                      if skills_dir.is_dir() else [])
        if minimal_install and len(skill_dirs) < EXPECTED_SKILLS:
            check(f"Skills installed: {len(skill_dirs)}", "skip",
                  "minimal install ships no skills")
        elif skills_dir.is_dir():
            check(f"Skills installed: {len(skill_dirs)}", len(skill_dirs) >= EXPECTED_SKILLS,
                  f"Expected ≥{EXPECTED_SKILLS} skills, found {len(skill_dirs)}")
        else:
            check("Skills directory", False, "Missing .claude/skills/")

        # Skills registry
        registry = claude_dir / "skills" / "skills-registry.json"
        if registry.exists():
            try:
                data = json.loads(registry.read_text())
                skill_ids = {s["id"] for s in data.get("skills", [])}
                # A removed skill name stays resolvable for one release through the
                # `renamed` alias map, so a consumer sees a RENAME and not a dangling
                # reference. Without something reading it the map is stored data that
                # changes no behaviour anywhere -- which is what it was when review
                # first asked who consumes it.
                # Read through skills.renamed_map so the parse lives in ONE place. It
                # was re-implemented inline here at first, which recreated the
                # duplicate-alias-logic defect in the same commit that deleted the
                # original instance of it.
                from claudekit.skills import renamed_map
                aliases = renamed_map(data)
                for agent, skills in data.get("agentMapping", {}).items():
                    for sid in skills:
                        if sid in skill_ids:
                            continue
                        if sid in aliases:
                            warn(f"  Registry: agent '{agent}' references '{sid}', "
                                 f"which was renamed to '{aliases[sid]}' — update the "
                                 f"reference before the alias is retired")
                        else:
                            warn(f"  Registry: agent '{agent}' references unknown skill '{sid}'")
                        checks_warned += 1
                # A skill on disk that nobody registered is invisible drift:
                # no agentMapping can reference it and no gate used to look for it.
                fs_skills = {d.name for d in (claude_dir / "skills").glob("*")
                             if (d / "SKILL.md").is_file()}
                for sid in sorted(fs_skills - skill_ids):
                    warn(f"  Registry: skill '{sid}' exists on disk but is not "
                         f"registered (create skills with `ck skill new`)")
                    checks_warned += 1
                # The half a consumer actually needs: WHICH of their files still
                # name the old id. An alias nobody can act on is an alias that
                # expires while the references are still broken.
                for old, new in sorted(aliases.items()):
                    if old in skill_ids or old in fs_skills:
                        # gen-registry --check refuses this, but it never runs in an
                        # installed tree -- which is the only place doctor runs. Left
                        # unhandled, the scan below tells the user to stop referencing
                        # a skill they still have.
                        warn(f"  Registry: alias '{old}' shadows a skill that still "
                             f"exists; remove it from `renamed`")
                        checks_warned += 1
                        continue
                    stale = _stale_alias_references(
                        claude_dir, old, claude_dir / "skills" / new / "SKILL.md")
                    if stale:
                        warn(f"  Registry: '{old}' was renamed to '{new}'; still "
                             f"referenced by {_stale_reference_summary(stale)}")
                        checks_warned += 1
                # The agent half of the rename window, over the SAME shared scan as
                # the skill half above -- written as a copy first, and review was right
                # that a copy drifts.
                from claudekit.skills import renamed_agents_map
                for old, spec in sorted(renamed_agents_map(data).items()):
                    new, kind = spec["to"], spec["kind"]
                    if (claude_dir / "agents" / f"{old}.md").is_file():
                        warn(f"  Registry: agent alias '{old}' shadows an agent that "
                             f"still exists; remove it from `renamedAgents`")
                        checks_warned += 1
                        continue
                    own = (claude_dir / "agents" / f"{new}.md" if kind == "agent"
                           else claude_dir / "skills" / new / "SKILL.md")
                    stale = _stale_alias_references(claude_dir, old, own)
                    if stale:
                        warn(f"  Registry: agent '{old}' became the {kind} '{new}'; "
                             f"still referenced by {_stale_reference_summary(stale)}")
                        checks_warned += 1
                check(f"Skills registry valid: {len(skill_ids)} skills, {len(data.get('agentMapping', {}))} agents", True)
            except (json.JSONDecodeError, KeyError) as e:
                check("Skills registry", False, f"Invalid JSON: {e}")
        elif minimal_install:
            check("Skills registry", "skip", "not shipped in minimal mode")
        else:
            check("Skills registry", False, "Missing skills-registry.json")

        # Operations scripts
        scripts_dir = claude_dir / "operations" / "scripts"
        for script in ["shared.py", "review-record.py", "transcript-miner.py"]:
            check(f"Script: {script}",
                  (scripts_dir / script).exists(),
                  f"Missing {scripts_dir / script}")

        _check_queue_events(check)

        # Hooks
        hooks_dir = claude_dir / "hooks"
        if hooks_dir.is_dir():
            for hook in ["pre-commit.sh", "post-implement.sh", "pre-push.sh", "pre-plan.sh", "post-tool-use.sh"]:
                hook_path = hooks_dir / hook
                if hook_path.exists():
                    is_exec = os.access(hook_path, os.X_OK)
                    check(f"Hook: {hook} {'(executable)' if is_exec else ''}",
                          True if is_exec else "warn",
                          f"Not executable. Run: chmod +x {hook_path}",
                          fix_cmd=f"chmod +x {hook_path}")
                else:
                    check(f"Hook: {hook}",
                          "skip" if minimal_install else "warn",
                          "not shipped in minimal mode" if minimal_install
                          else "Not installed (minimal mode?)")

        # settings.json
        settings = claude_dir / "settings.json"
        if settings.exists():
            try:
                data = json.loads(settings.read_text(encoding="utf-8"))
                _probe = ("python3 -c " + shlex.quote(_SETTINGS_TYPE_PROBE) + " "
                          + shlex.quote(str(settings.resolve())))
                if not isinstance(data, dict):
                    check("settings.json", False,
                          "settings.json parses but the top level is a "
                          f"{type(data).__name__}, expected an object; "
                          "fix by hand, then re-run doctor", fix_cmd=_probe)
                elif not isinstance(data.get("hooks", {}), dict):
                    check("settings.json", False,
                          "settings.json parses but hooks is a "
                          f"{type(data.get('hooks')).__name__}, expected an object; "
                          "fix by hand, then re-run doctor", fix_cmd=_probe)
                else:
                    hook_events = list(data.get("hooks", {}).keys())
                    check(f"settings.json valid: {len(hook_events)} hook events", True)
            except (ValueError, OSError) as e:
                label = "Invalid JSON" if isinstance(e, json.JSONDecodeError) else "Unreadable"
                check("settings.json", False,
                      f"{label}: {e}; shows where the JSON is broken; fix it by hand "
                      "(the file is user-owned), then re-run doctor",
                      fix_cmd="python3 -m json.tool " + shlex.quote(str(settings.resolve())))
        else:
            check("settings.json",
                  "skip" if minimal_install else "warn",
                  "not shipped in minimal mode" if minimal_install
                  else "No Claude Code hooks configured")

        # Every hook COMMAND in settings.json must resolve to an installed FILE.
        # This is the mechanical guard for the whole bug class: a wired hook that
        # was never delivered makes Claude Code run `python3 <missing>`, which
        # exits 2 -- and exit 2 on PreToolUse blocks every tool call. The older
        # checks (hardcoded .sh list + "is settings.json valid JSON") reported a
        # healthy install on a completely blocked project. is_file(), not
        # exists(): a directory named foo.py is not a runnable hook.
        if settings.exists():
            try:
                settings_text = settings.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                settings_text = ""
            wired = _required_hook_scripts(settings_text)
            unresolved = sorted(n for n in wired if not (hooks_dir / n).is_file())
            if not wired:
                check("Wired hooks resolve", "warn",
                      "settings.json wires no hook scripts")
            elif unresolved:
                check(f"Wired hooks resolve ({len(wired)} referenced)", False,
                      "settings.json references missing hooks: "
                      + ", ".join(unresolved)
                      + " - every tool call is blocked. Run: claudekit update",
                      fix_cmd="ck update")
            else:
                check(f"Wired hooks resolve ({len(wired)} referenced)", True)

        # Every helper a hook INVOKES BY PATH must be installed too. The check above is
        # derived from settings.json, so it sees only what Claude Code calls directly --
        # and `dispatch.sh` calls `dispatch_resolve.py`, which settings.json never
        # mentions. An install that lost only the resolver blocks EVERY PreToolUse call
        # (the dispatcher fails closed when the registry cannot be resolved) while every
        # settings.json-derived check still passes: measured with the resolver deleted,
        # NO check failed at all. That is the same "healthy install on a completely
        # blocked project" the wired-hook check above exists to end, re-entered through
        # a file that check cannot see.
        if hooks_dir.is_dir():
            shell_hooks = sorted(hooks_dir.glob("*.sh"))
            invoked = _invoked_sibling_scripts(hooks_dir)
            missing_helpers = sorted(n for n in invoked if not (hooks_dir / n).is_file())
            if not shell_hooks:
                check("Hook helper scripts resolve", "skip",
                      "no shell hooks installed")
            elif not invoked:
                # Never silently green: a derivation that stops matching would make
                # this check vacuous, which is worse than not having it.
                check("Hook helper scripts resolve", "warn",
                      f"{len(shell_hooks)} shell hook(s) installed but none invokes a "
                      "sibling helper - the derivation may have stopped matching")
            elif missing_helpers:
                check(f"Hook helper scripts resolve ({len(invoked)} invoked)", False,
                      "hooks invoke missing helpers: " + ", ".join(missing_helpers)
                      + " - every tool call is blocked. Run: claudekit update",
                      fix_cmd="ck update")
            else:
                check(f"Hook helper scripts resolve ({len(invoked)} invoked)", True)

        # Hooks emit their typed events through `import claudekit` (lib.sh
        # ck_emit_hook_decision). When that import fails the event log silently stays
        # empty; surface it here instead of letting the degrade go unseen.
        if hooks_dir.is_dir() and any(hooks_dir.glob("*.sh")):
            can_import, import_detail = _hooks_can_import_claudekit(Path.cwd(), "python3")
            check("Hooks can import claudekit (event log)",
                  True if can_import else "warn",
                  "claudekit not importable from hooks; run: pip install claudekit-agents"
                  + (f" ({import_detail})" if import_detail else ""),
                  fix_cmd="pip install claudekit-agents")

        # Config.json
        config = hooks_dir / "config.json" if hooks_dir.is_dir() else None
        if config and config.exists():
            try:
                data = json.loads(config.read_text(encoding="utf-8"))
                project = data.get("project", {}) if isinstance(data, dict) else {}
                if not isinstance(data, dict):
                    check("Hooks config.json", False, "must be a JSON object" + _FORCE_HINT,
                          fix_cmd="ck update --force")
                elif not isinstance(project, dict):
                    check("Hooks config.json", False,
                          '"project" must be an object' + _FORCE_HINT,
                          fix_cmd="ck update --force")
                else:
                    for cmd_name in ["build_cmd", "test_cmd", "lint_cmd"]:
                        val = project.get(cmd_name, "")
                        if not val:
                            check(f"config.json: {cmd_name} not configured", "warn",
                                  f"set project.{cmd_name} in .claude/hooks/config.json, "
                                  "or run: ck adapt", fix_cmd="ck adapt")
                    check("Hooks config.json valid", True)
                    _check_config_schema(data, check)
            except (ValueError, OSError) as e:
                label = "Invalid JSON" if isinstance(e, json.JSONDecodeError) else "Unreadable"
                check("Hooks config.json", False, f"{label}: {e}" + _FORCE_HINT,
                      fix_cmd="ck update --force")

    # Profiles: is the declaration still true of the hooks that shipped with it?
    # Absent profiles is a SKIP (a pre-profile or --minimal install is not
    # unhealthy); a present-but-drifted set is a failure, so --strict reddens.
    profiles_root = Path(".")
    if not (claude_dir / "profiles").is_dir():
        check("Profile declarations", "skip",
              "no .claude/profiles/ — this install predates layered profiles")
    else:
        from claudekit import profiles as _prof
        _names = _prof.list_profiles(profiles_root)
        if not _names:
            check("Profile declarations", False,
                  f"{claude_dir / 'profiles'} exists but holds no profile.json",
                  fix_cmd="ck update --force")
        else:
            try:
                _problems = _prof.check_declarations(profiles_root)
            except _prof.ProfileError as exc:
                _problems = [str(exc)]
            if _problems:
                check("Profile declarations match hook guards", False,
                      "; ".join(_problems[:3]), fix_cmd="ck update --force")
            else:
                check(f"Profile declarations match hook guards "
                      f"({len(_names)} profiles, active: {_prof.select_name(profiles_root)})",
                      True)

    # Install-vs-kit version drift. The manifest already records the version this
    # project was installed from (install.sh writes it); comparing that to the
    # running __version__ turns "how far behind is this project" into a doctor line
    # instead of a hand-kept fleet spreadsheet.
    #
    # The SEVERITY is deliberately not uniform, because the fleet's steady state is
    # many projects sharing one global ClaudeKit install with staggered syncs. A
    # warning on ANY difference would redden `ck doctor --strict` - a gate this
    # repo lists in its own Definition of Done - across every project the moment a
    # release lands, which trains people to ignore it. So:
    #   major/minor apart -> warn: the project is genuinely behind a feature or
    #     breaking change, and --strict is right to say so;
    #   patch apart       -> a plain informational line, routed around check() on
    #     purpose so it can touch neither the readiness score nor --strict;
    #   equal             -> pass;
    #   absent/ejected/unparseable version -> skip, per the skip contract above.
    _drift_manifest = _load_manifest(".")
    _installed_version = (_drift_manifest or {}).get("version")
    _recorded_semver = _parse_semver(_installed_version)
    _running_semver = _parse_semver(__version__)
    if _recorded_semver is None or _running_semver is None:
        check("Install version recorded", "skip",
              f"no comparable version in {MANIFEST_NAME} "
              f"(recorded {_installed_version!r}) — ejected, hand-managed or "
              "installed before provenance was stamped")
    elif _recorded_semver == _running_semver:
        check(f"Install matches kit v{__version__}", True)
    elif _recorded_semver[:2] == _running_semver[:2]:
        # Patch-level only: reported, never scored. Nobody is expected to act on it.
        info(f"Install version differs by patch only: this project records "
             f"v{_installed_version}, the claudekit package on this machine is "
             f"v{__version__} — informational, no action needed")
    else:
        check(f"Install version drift: this project records v{_installed_version}, "
              f"the claudekit package on this machine is v{__version__}",
              "warn",
              "if the project is the older one, refresh it: `ck update` (or re-run "
              "install.sh against it); if the project is NEWER, it is this machine's "
              "installed claudekit package that is stale, not the project")

    # An ejected install is self-managed by design: no manifest, every asset
    # kept. That is healthy, so it reports as a skip and cannot redden --strict.
    if (claude_dir / EJECT_NAME).is_file() and not (claude_dir / MANIFEST_NAME).is_file():
        _ej = _load_eject_record(".") or {}
        check("Install ejected (self-managed, no kit manifest)", "skip",
              f"ejected from v{_ej.get('ejected_from_version', '?')} "
              f"on {_ej.get('ejected_utc', '?')} — `ck update` re-adopts it")

    # Instruction conflicts: CLAUDE.md, skills and agents that contradict a gate.
    from claudekit import instruction_conflicts
    _ic_hits = instruction_conflicts.scan_project(Path("."))
    if _ic_hits:
        _ic = _ic_hits[0]
        check(f"Instruction conflicts: {len(_ic_hits)} line(s) contradict a gate", "warn",
              f"{_ic.path}:{_ic.line} [{_ic.rule_id}] {_ic.rule}; {_ic.fix} "
              "(all hits: python3 -m claudekit.instruction_conflicts)")
    else:
        check("Instruction conflicts: none", True)

    # Agent memory: an agent declaring `memory: project` reads
    # .claude/agent-memory/<agent>/MEMORY.md. A missing file is silence, not an
    # error, so without this check the feature can be dead fleet-wide unnoticed.
    _mem_agents = []
    _agents_dir = claude_dir / "agents"
    if _agents_dir.is_dir():
        for _af in sorted(_agents_dir.glob("*.md")):
            try:
                if any(line.strip() == "memory: project"
                       for line in _af.read_text(encoding="utf-8").splitlines()[:40]):
                    _mem_agents.append(_af.stem)
            except OSError:
                continue
    if not _mem_agents:
        # A minimal install declares none. Reporting absence-by-design as a skip
        # keeps it out of the passed count AND out of --strict.
        check("Agent memory (no agent declares memory: project)", "skip",
              "not applicable to this install")
    else:
        _have = [a for a in _mem_agents
                 if (claude_dir / "agent-memory" / a / "MEMORY.md").is_file()]
        _missing = [a for a in _mem_agents if a not in _have]
        _oversize = []
        _near = []
        for _a in _have:
            _mf = claude_dir / "agent-memory" / _a / "MEMORY.md"
            try:
                _n = len(_mf.read_text(encoding="utf-8").splitlines())
            except OSError:
                continue
            if _n > 200:
                _oversize.append(_a)
            elif _n > 160:
                _near.append(_a)
        if not _have:
            # NOT ADOPTED. Zero agents served, whether .claude/agent-memory/ is
            # absent, empty, or holds only the README -- all four shapes are
            # functionally identical and none is a defect in an install that
            # predates the scaffold. Reported exactly as a missing
            # .claude/profiles/ is. Warning here reddened --strict on every
            # pre-existing install INCLUDING this repo, whose agent-memory/ holds
            # empty agent directories and no MEMORY.md at all -- so keying the
            # skip on the directory's existence (revision 2) did not work.
            check("Agent memory", "skip",
                  f"no memory files yet for {len(_mem_agents)} declaring agent(s) — "
                  f"this install predates the memory scaffold; re-run install.sh")
        elif _missing:
            # PARTIALLY ADOPTED: some agents are served and some are not. This is
            # the genuine defect -- the scaffold was created, then drifted.
            check(f"Agent memory: {len(_have)}/{len(_mem_agents)} "
                  f"agents have a memory file", "warn",
                  f"no MEMORY.md for: {', '.join(_missing)} — these agents declare "
                  f"`memory: project` but have nowhere to read from, so nothing "
                  f"accumulates; re-run install.sh to create the scaffold")
        elif _oversize:
            # Claude Code loads only the first 200 lines / 25 KB. Past that the
            # agent silently reads half a memory it believes is whole. This takes
            # priority over the 160-line warning below: already truncating beats
            # about to.
            check(f"Agent memory: {len(_oversize)} file(s) past the 200-line "
                  f"truncation cliff", "warn",
                  f"prune {', '.join(_oversize)} — Claude Code loads only the first "
                  f"200 lines / 25 KB and truncates the rest silently")
        elif _near:
            # 80% of the cap. Warning only once a file is ALREADY truncating is a
            # warning that arrives after the loss, so this fires while there is
            # still room to prune deliberately.
            check(f"Agent memory: {len(_near)} file(s) within 40 lines of the "
                  f"200-line cliff", "warn",
                  f"prune {', '.join(_near)} soon — past 200 lines Claude Code "
                  f"loads only the first 200 and truncates the rest silently")
        else:
            check(f"Agent memory: {len(_mem_agents)} agents, all with a readable "
                  f"MEMORY.md", True)

    # Skills profile. Checked ONLY when the project has one, so an install without a
    # profile keeps exactly the checks -- and the readiness score -- it had before.
    # Malformed or escaping = failure; a stale skill name = warning, because a kit
    # update that removes a skill must not turn every downstream doctor red.
    if claude_dir.is_dir() and (claude_dir / "skills-profile.json").is_file():
        from claudekit import skill_fit
        _sp_errors, _sp_warnings = skill_fit.profile_findings(Path("."))
        if _sp_errors:
            check("Skills profile", False, "; ".join(_sp_errors))
        elif _sp_warnings:
            check("Skills profile", "warn", "; ".join(_sp_warnings))
        else:
            check("Skills profile: every reference resolves", True)

    # Skill roles. Reported only when a binding exists or a role agent's `skills:` key
    # drifted from the profile, so a profile without roles keeps its checks and score.
    # Skipped when the profile itself failed above: one cause, one failure.
    if (claude_dir.is_dir() and (claude_dir / "skills-profile.json").is_file()
            and not _sp_errors):
        from claudekit import skill_roles
        _sr_errors, _sr_warnings, _sr_bound = skill_roles.findings(Path("."))
        if _sr_errors:
            check("Skill roles", False, "; ".join(_sr_errors))
        elif _sr_warnings:
            check("Skill roles", "warn", "; ".join(_sr_warnings))
        elif _sr_bound:
            check(f"Skill roles: {_sr_bound} bound skill preload(s) resolve", True)

    # Skill visibility. Runs whenever a profile OR any skillOverrides exists, so a
    # committed settings.json hiding a safety-rail skill fails even without a profile.
    if claude_dir.is_dir():
        from claudekit import skill_fit
        _sv = skill_fit.enforcement_status(Path("."))
        _sv_profile = (claude_dir / "skills-profile.json").is_file()
        if _sv["protected_hidden"]:
            check("Skill visibility", False,
                  "skillOverrides hides protected skill(s): "
                  + ", ".join(_sv["protected_hidden"]) + " -- set them to \"on\"")
        elif _sv["diverged"]:
            check("Skill visibility", "warn",
                  "profile and settings diverge: " + "; ".join(_sv["diverged"])
                  + " -- run `ck skill apply`")
        elif _sv["hidden"] or _sv_profile:
            check(f"Skill visibility: {len(_sv['hidden'])} skill(s) hidden via "
                  f"skillOverrides, ~{_sv['tokens_saved']} always-on tokens saved", True)

    # Skill suggestions from other projects' published cards. Informational only --
    # routed around check() on purpose, like the patch-level version note, so it can
    # touch neither the readiness score nor --strict. Read-only, and only when the
    # user-level registry exists; any error reading it stays silent.
    if claude_dir.is_dir():
        from claudekit import skill_fit
        try:
            _suggested = (len(skill_fit.match(Path("."))["suggestions"])
                          if skill_fit.registry_dir().is_dir() else 0)
        except (skill_fit.SkillFitError, OSError, ValueError):
            _suggested = 0
        if _suggested:
            info(f"{_suggested} skill suggestion(s) from other projects "
                 f"— run `ck skill match`")

    # Summary
    print(f"\n{'='*40}")
    total = checks_passed + checks_failed + checks_warned + checks_skipped
    print(f"  Passed:   {C.GREEN}{checks_passed}{C.NC}/{total}")
    if checks_skipped:
        print(f"  Skipped:  {C.CYAN}{checks_skipped}{C.NC}/{total} (not applicable to this install)")
    if checks_warned:
        print(f"  Warnings: {C.YELLOW}{checks_warned}{C.NC}/{total}")
    if checks_failed:
        print(f"  Failed:   {C.RED}{checks_failed}{C.NC}/{total}")
    score = _readiness_score(checks_passed, checks_warned, checks_failed)
    # The applicable count is part of the number. Skips leave the denominator, so a
    # --minimal install scored 100/100 while the --full superset of it scored 95:
    # minimal drops exactly the checks that can WARN, while full keeps the three blank
    # project-command warnings it ships with by design. The score is therefore
    # comparable within an install mode and NOT across them. Printed on BOTH branches so
    # the format is stable and greppable -- a clause that appears only when something
    # was skipped is absent on the --full install whose 95 is the actual puzzle.
    _applicable = checks_passed + checks_warned + checks_failed
    tally.update(passed=checks_passed, warned=checks_warned,
                 failed=checks_failed, applicable=_applicable, score=score,
                 skipped=checks_skipped)
    print(f"  Readiness: {score}/100 "
          f"({_applicable} applicable, {checks_skipped} not)")
    print(f"{'='*40}\n")

    if checks_failed:
        err("Some checks failed. Fix the issues above.")
        return 1
    elif checks_warned:
        if getattr(args, "strict", False):
            err("Warnings present and --strict is set.")
            return 1
        if checks_skipped:
            warn(f"All applicable checks passed with warnings "
                 f"({checks_skipped} not applicable to this install).")
        else:
            warn("All checks passed with warnings.")
    else:
        if checks_skipped:
            ok(f"All applicable checks passed ({checks_skipped} not applicable "
               "to this install).")
        else:
            ok("All checks passed!")

    # The floor is checked LAST and can only ADD a failure. Every hard failure
    # above has already returned on its own message, so a --min-score that the
    # install clears can never mask one.
    min_score = getattr(args, "min_score", None)
    if min_score is not None and score < min_score:
        tally["below_min_score"] = min_score
        err(f"Readiness {score}/100 is below the required minimum of {min_score}.")
        return 1
    return 0


def cmd_agents(args):
    """List installed agents."""
    agents_dir = Path(".claude/agents")
    if not agents_dir.is_dir():
        err("No agents found. Run: claudekit init")
        return 1

    print(f"\n{C.BOLD}Installed Agents{C.NC}\n")
    for f in sorted(agents_dir.glob("*.md")):
        if f.name in ("HANDOFF_PROTOCOL.md", "QUICK_START.md"):
            continue
        # Parse frontmatter
        text = f.read_text()
        name = f.stem
        model = "unknown"
        desc = ""
        if text.startswith("---"):
            try:
                end = text.index("---", 3)
                fm = text[3:end]
                for line in fm.strip().split("\n"):
                    if line.startswith("name:"):
                        name = line.split(":", 1)[1].strip()
                    elif line.startswith("model:"):
                        model = line.split(":", 1)[1].strip()
                    elif line.startswith("description:"):
                        desc = line.split(":", 1)[1].strip()[:80]
            except ValueError:
                pass
        print(f"  {C.CYAN}{name:20}{C.NC} model={model:8} {desc}")
    print()
    return 0


MANIFEST_NAME = ".claudekit-manifest.json"
# Written by `ck eject` in the manifest's place: the receipt that this project
# was once kit-managed, kept so the provenance survives the manifest's removal.
EJECT_NAME = ".claudekit-ejected.json"

# Kit-managed asset locations inside .claude/ (what installs create and what
# diff-without-a-manifest may safely compare against the kit source tree).
MANAGED_DIRS = ("agents", "commands", "skills", "hooks", "operations/scripts")
MANAGED_FILES = ("settings.json",)
# Never compared: expected to differ per-project or generated at runtime.
DIFF_IGNORED = {"hooks/config.json", "settings.local.json"}
# Receipted, but the kit owns only PART of the file: a marked region in
# CLAUDE.project.md, four keys under `project` in config.json. `ck adapt` writes
# into these, so `ck uninstall` must never delete them -- the rest of each file is
# the user's. MUST STAY IN STEP WITH claudekit.adapt.PARTIAL_OWNED_RELS.
#
# The class lives HERE and not in the receipt, and that is load-bearing. A
# `"partial": true` beside the hash fails three ways: `files` is a flat
# rel -> sha256-string map that `_classify_manifest` compares with `==`, so an
# object value makes every such file read `modified` forever; `--force` below makes
# `removable` every listed path that exists, so a per-entry skip is bypassed; and
# install.sh rebuilds `files` from a bare directory walk, so any install or
# `ck update` silently drops the flag and regains delete rights. A safety property
# that evaporates on the most routine command is not a safety property.
PARTIAL_OWNED = {"local/CLAUDE.project.md", "local/CONSTITUTION.md",
                 "hooks/config.json"}
DIFF_IGNORED_NAMES = {"compact-counter.txt", "cost-tracker.log"}  # hook runtime state


def _sha256(path):
    import hashlib
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def _manifest_base(target):
    """The install writes the manifest into <target>/.claude/ with file paths
    relative to that directory."""
    return Path(target) / ".claude"


def _load_manifest(target):
    """Load a target project's install manifest, or return None."""
    mpath = _manifest_base(target) / MANIFEST_NAME
    if not mpath.exists():
        return None
    try:
        return json.loads(mpath.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def _load_eject_record(target):
    """Load a project's eject receipt, or return None.

    A present-but-unreadable receipt is NOT the same state as an absent one:
    returning None for it makes cmd_update treat an ejected project as a legacy
    pre-manifest install and reinstall it as `full`, and makes doctor withdraw a
    --minimal install's excuse. Both are silent downgrades, so the read failure
    is announced even though the caller still degrades to None.
    """
    epath = _manifest_base(target) / EJECT_NAME
    if not epath.exists():
        return None
    try:
        return json.loads(epath.read_text())
    except (json.JSONDecodeError, OSError) as e:
        warn(f"{EJECT_NAME} is present but unreadable ({e}); treating this "
             "project as if it had never been ejected")
        return None


def _managed_files(base):
    """Paths (relative to ``base``, POSIX separators) of kit-managed assets
    under a .claude tree. Skips runtime artifacts and per-project overrides."""
    found = []
    for rel in MANAGED_FILES:
        if (base / rel).is_file():
            found.append(rel)
    for d in MANAGED_DIRS:
        droot = base / d
        if not droot.is_dir():
            continue
        for root, dirs, names in os.walk(droot):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            for n in names:
                if n.endswith((".pyc", ".log")) or n in DIFF_IGNORED_NAMES:
                    continue
                rel = (Path(root) / n).relative_to(base).as_posix()
                if rel not in DIFF_IGNORED:
                    found.append(rel)
    return found


def _diff_against_source(target, root):
    """Manifest-less fallback: compare a project's managed assets against the
    kit source tree. Provenance is unknown (no install-time hashes), so a
    difference only means "not the current kit version"."""
    base = _manifest_base(target)
    kit = root / ".claude"
    proj = set(_managed_files(base))
    kitf = set(_managed_files(kit))
    identical, differs, custom, not_installed = [], [], [], []
    for rel in sorted(proj | kitf):
        if rel in proj and rel in kitf:
            (identical if _sha256(base / rel) == _sha256(kit / rel) else differs).append(rel)
        elif rel in proj:
            custom.append(rel)
        else:
            not_installed.append(rel)
    return identical, differs, custom, not_installed


def _classify_manifest(target, manifest):
    """Compare installed files against the manifest.

    Returns (modified, missing, unchanged) lists of paths relative to .claude/.
    """
    base = _manifest_base(target)
    modified, missing, unchanged = [], [], []
    for rel, expected in sorted(manifest.get("files", {}).items()):
        path = base / rel
        if not path.exists():
            missing.append(rel)
            continue
        actual = _sha256(path)
        if actual == expected:
            unchanged.append(rel)
        else:
            modified.append(rel)
    return modified, missing, unchanged


def cmd_diff(args):
    """Show local modifications to ClaudeKit-managed files (vs. the manifest,
    falling back to a kit-source comparison for pre-manifest installs)."""
    target = Path(args.target or ".").resolve()
    manifest = _load_manifest(target)
    root = find_claudekit_root()

    if manifest is None:
        if root is None or not (root / ".claude").is_dir():
            err(f"No {MANIFEST_NAME} found in {target} and no kit source available "
                "for fallback comparison. Set CLAUDEKIT_HOME or run: claudekit init")
            return 1
        if not (_manifest_base(target)).is_dir():
            err(f"No .claude/ directory in {target}. Run: claudekit init")
            return 1
        identical, differs, custom, not_installed = _diff_against_source(target, root)
        print(f"\n{C.CYAN}ClaudeKit diff{C.NC} — no install manifest (pre-manifest "
              f"install); comparing against kit source at {root}\n")
        warn("Provenance unknown: 'differs' may be a local edit OR an older kit version.")
        for rel in differs:
            warn(f"differs:       {rel}")
        for rel in custom:
            info(f"custom:        {rel}")
        for rel in not_installed[:15]:
            print(f"    not installed: {rel}")
        if len(not_installed) > 15:
            print(f"    ... and {len(not_installed) - 15} more not installed")
        print(f"\n  {len(identical)} identical, {len(differs)} differ, "
              f"{len(custom)} custom, {len(not_installed)} not installed.")
        info("Run `claudekit update` to refresh (backs up first, preserves custom assets).")
        return 0

    modified, missing, unchanged = _classify_manifest(target, manifest)
    print(f"\n{C.CYAN}ClaudeKit diff{C.NC} — installed v{manifest.get('version', '?')} "
          f"({manifest.get('mode', '?')} mode)\n")
    base = _manifest_base(target)
    kit = (root / ".claude") if root else None
    for rel in modified:
        label = "modified"
        if kit is not None:
            kit_hash = _sha256(kit / rel) if (kit / rel).exists() else None
            expected = manifest.get("files", {}).get(rel)
            actual = _sha256(base / rel)
            if actual == kit_hash:
                label = "kit-updated"      # already matches the newer kit source
            elif kit_hash == expected:
                label = "locally modified"  # kit unchanged; the edit is local
            elif kit_hash is not None:
                label = "both changed"      # local edit AND the kit moved on
        warn(f"{label}: {rel}")
    for rel in missing:
        err(f"missing:  {rel}")
    custom = sorted(set(_managed_files(base)) - set(manifest.get("files", {})))
    for rel in custom:
        info(f"custom:   {rel}")
    if not modified and not missing:
        ok(f"All {len(unchanged)} managed files match the manifest"
           + (f" ({len(custom)} custom files besides)." if custom else "."))
    else:
        print(f"\n  {len(modified)} modified, {len(missing)} missing, "
              f"{len(unchanged)} unchanged, {len(custom)} custom.")
    return 0


def cmd_eject(args):
    """Stop managing this project as part of the kit, without touching a file.

    `init`/`update` adopt, `uninstall` removes -- there was nothing in between,
    so a project that wanted to keep its assets but leave the fleet had to
    either keep drifting under a manifest that no longer described it, or
    delete the assets to be rid of the manifest.

    Eject removes exactly one file, the manifest, after copying its full
    contents into the eject record written in its place. No asset is read,
    rewritten, or deleted, and local modifications are preserved by
    construction: preserving them is the point, so unlike uninstall this
    command has no reason to refuse on mixed ownership.

    It is reversible -- `ck init`/`ck update` write a fresh manifest and
    re-adopt the project -- and recoverable by hand, because the record it
    leaves carries every path and digest the manifest held.
    """
    import datetime
    target = Path(args.target or ".").resolve()
    base = _manifest_base(target)
    manifest = _load_manifest(target)

    if manifest is None:
        if (base / EJECT_NAME).is_file():
            err(f"{target} is already ejected ({EJECT_NAME} present, no manifest).")
            info("Run `claudekit update` to re-adopt it into kit management.")
            return 1
        err(f"No {MANIFEST_NAME} found in {target}. Nothing to eject.")
        return 1

    modified, missing, unchanged = _classify_manifest(target, manifest)
    listed = sorted(manifest.get("files", {}).keys())

    print(f"\n{C.CYAN}ClaudeKit eject{C.NC} — installed v{manifest.get('version', '?')} "
          f"({manifest.get('mode', '?')} mode)\n")
    info(f"  {len(listed)} managed file(s) stay exactly where they are")
    info(f"  {len(unchanged)} unchanged, {len(modified)} locally modified, "
         f"{len(missing)} already absent")
    info(f"  {MANIFEST_NAME} is replaced by {EJECT_NAME}")

    if getattr(args, "dry_run", False):
        info("[dry-run] nothing written.")
        return 0

    if not getattr(args, "yes", False):
        try:
            resp = input(f"Eject {target} from ClaudeKit management? [y/N] ")
        except EOFError:
            # No stdin (a pipeline, a CI step): the safe reading of "no answer"
            # for a state change is no, not a traceback.
            resp = ""
        if resp.strip().lower() not in ("y", "yes"):
            info("Aborted.")
            return 0

    stamp = getattr(args, "stamp", None) or datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    record = {
        "ejected_from_version": manifest.get("version"),
        "mode": manifest.get("mode"),
        # `language` sits beside `mode` for the same reason: cmd_update reads
        # both back to reinstall the project as it was. Leaving it only inside
        # `manifest` below made the round trip silently reinstall a
        # `--language rust` project as `generic`, because install.sh applies a
        # language template -- the same field-dropped-on-round-trip bug as mode,
        # one field over.
        "language": manifest.get("language"),
        "ejected_utc": stamp,
        "file_count": len(listed),
        "files": manifest.get("files", {}),
        "modified_at_eject": modified,
        "missing_at_eject": missing,
        # The whole receipt verbatim, not a summary of it. The convenience keys
        # above cover what doctor and this command read; this covers everything
        # else the installer wrote (installed_at, language, the source commit
        # pin), so "reconstruct the manifest by hand from the record" is
        # literally true rather than true of the fields we happened to pick.
        "manifest": manifest,
    }
    try:
        (base / EJECT_NAME).write_text(json.dumps(record, indent=2) + "\n")
    except OSError as e:
        err(f"could not write {EJECT_NAME}: {e}")
        return 1

    # Only now, with the provenance already on disk, does the manifest go.
    try:
        (base / MANIFEST_NAME).unlink()
    except OSError as e:
        err(f"wrote {EJECT_NAME} but could not remove the manifest: {e}")
        return 1

    ok(f"Ejected. {len(listed)} file(s) kept; provenance in {base / EJECT_NAME}")
    info("`claudekit diff` now compares against the kit source, not a receipt.")
    info("`claudekit update` re-adopts this project if you change your mind.")
    return 0


def _adapt_read_only(target, detected, report, adaptmod, mcpmod, profilesmod):
    """The half of `ck adapt` that only READS: profile resolution on both axes, the
    four commands, and the MCP budget. Returns (posture, stack_profile, commands,
    sources); every failure it can hit becomes a reported step rather than a raise,
    and the caller owns the exit code.

    Factored out because the EJECTED branch needs exactly this and nothing else. A
    second copy there would be two adaptation code paths inside one verb -- the
    duplication task 008 exists to stop, and the shape that lets a report and the
    behaviour it describes drift apart.
    """
    # --- profiles. Two AXES, not one. The posture profile governs hook enablement;
    # the STACK profile carries the MCP budget and the stack command defaults. All
    # three posture profiles declare `"mcp": {}`, which resolves to no budget at all,
    # so reading a budget off the posture would make the budget claim unfalsifiable.
    installed = profilesmod.list_profiles(target)
    posture = None
    stack_profile = None
    if not installed:
        minimal = "no profiles installed (minimal install); MCP budget unbounded"
        report.step("profile", adaptmod.SKIPPED, minimal)
        report.note(minimal)
    else:
        try:
            posture = profilesmod.resolve(target).name
        except profilesmod.ProfileError as exc:
            # A FAILED step, never a bare `return 1`: this function's contract is a
            # 4-tuple and the caller unpacks it, so returning an int raised
            # `TypeError: cannot unpack non-iterable int object` on the user's
            # console -- reachable from a target-controlled
            # `.claude/profiles/local.json`. It also bypassed the caller's
            # `skip_the_rest`, so six steps vanished from the report, and on the
            # ejected branch (which discards the return value) the report printed
            # TWICE with two different step sets. The caller checks `report.failed`
            # and owns the single exit.
            report.step("profile", adaptmod.FAILED, str(exc))
            return None, None, {}, {}
        stack_profile = detected.stack if detected.stack in installed else None
        report.step("profile", adaptmod.DONE,
                    f"posture={posture}; stack={stack_profile or 'none matched'}")

    # --- the four commands. Detection wins where it found evidence; the stack
    # profile fills the rest. Never ClaudeKit's own pytest/ruff into someone else's
    # push hook: a profile value is the STACK's documented default, not this repo's.
    commands = dict(detected.commands)
    sources = dict(detected.command_sources)
    if stack_profile:
        try:
            resolved_stack = profilesmod.resolve(target, stack_profile)
            for key in adaptmod.COMMAND_KEYS:
                if commands.get(key) or key in detected.refused:
                    continue
                value = resolved_stack.value("stack", key)
                if not value:
                    continue
                # Filtered like any other source. A profile lives in the TARGET's
                # `.claude/profiles/`, so it is repository content, and a NEW one is
                # unreceipted -- the Class 1 pre-flight reports only MODIFIED
                # receipted files, so it cannot see it and refuses nothing.
                char = adaptmod.unsafe_to_write(value)
                if char is not None:
                    detected.refused[key] = (
                        f"{key} in profile {stack_profile!r} contains {char!r}, so it "
                        f"is shell composition rather than a single command; refusing "
                        f"to write it into a file the hooks execute")
                    continue
                commands[key] = value
                sources[key] = f"profile:{stack_profile}"
        except profilesmod.ProfileError as exc:
            report.note(f"stack profile {stack_profile!r} did not resolve: {exc}")
    for reason in sorted(detected.refused.values()):
        report.note(reason)
    if commands:
        report.step("commands", adaptmod.DONE, "; ".join(
            f"{key}={commands[key]!r} (from {sources.get(key, 'unknown')})"
            for key in adaptmod.COMMAND_KEYS if commands.get(key)))
    elif detected.refused:
        report.step("commands", adaptmod.SKIPPED,
                    "every derived command was refused as shell composition; set "
                    "them deliberately")
    else:
        report.step("commands", adaptmod.SKIPPED,
                    "nothing on disk evidenced a build, test, lint or coverage "
                    "command")
    if detected.stack is None:
        report.note(
            f"no stack profile matched; MCP budget unbounded; posture "
            f"{posture or 'unresolved'!r}; "
            + ("wrote no build/test commands" if not commands
               else "wrote only the commands evidence supported"))

    # --- MCP. Budget only, because adapt adds no server: recording a budget that is
    # not enforced would be the dishonest report this contract forbids.
    if not installed:
        report.step("mcp", adaptmod.SKIPPED,
                    "no profiles installed (minimal install); MCP budget unbounded")
    elif stack_profile is None:
        report.step("mcp", adaptmod.SKIPPED,
                    "no stack profile matched; MCP budget unbounded")
    else:
        try:
            name, max_servers, max_tools = mcpmod.budget(target, stack_profile)
            ledger = mcpmod.load_ledger(target)
            declared = mcpmod.declared_tools(ledger)
            servers = len(mcpmod.load_config(target).get("mcpServers", {}))
            breach = []
            if max_servers is not None and servers > max_servers:
                breach.append(f"{servers} server(s) against max_servers {max_servers}")
            if max_tools is not None and declared > max_tools:
                breach.append(f"{declared} tool(s) against max_tools {max_tools}")
            if breach:
                report.step("mcp", adaptmod.SKIPPED,
                            f"budget {name!r} already breached — " + "; ".join(breach)
                            + "; adapt added no server")
                report.note("MCP is over budget: `ck mcp list` and remove a server "
                            "before adding another")
            else:
                report.step("mcp", adaptmod.DONE,
                            f"budget {name!r}: {servers}/"
                            f"{'unbounded' if max_servers is None else max_servers}"
                            f" server(s), {declared}/"
                            f"{'unbounded' if max_tools is None else max_tools} tool(s)")
        except mcpmod.MCPError as exc:
            report.step("mcp", adaptmod.SKIPPED, str(exc))
    return posture, stack_profile, commands, sources


def cmd_adapt(args):
    """Configure ClaudeKit for the project it is pointed at, and report honestly.

    Two branches, because they have genuinely different shapes:

    * **Adopted** (`.claude/` present) -- classify against the PRE-EXISTING receipt,
      refuse on a modified whole-file kit asset, then resolve profiles, wire MCP and
      memory, and do the Class 2 writes. The installer is NEVER invoked here:
      `ck update` is `install.sh --force`, which `mv`s an existing `.claude/` aside
      unconditionally and consults no manifest, so reaching it would relocate the
      user's unreceipted files. Unreachable by construction rather than by claim.
    * **Fresh** (`.claude/` ABSENT) -- INSTALLS, by calling `cmd_init` with
      `mode="full"`, and then adapts the tree it just created. Safe because `.claude/`
      is ABSENT: install.sh's `mv .claude .claude.bak-*` has nothing to move. That
      absence is the whole guarantee -- `force=False` does NOT add one here, because the
      same call passes `yes=True` and install.sh's existence prompt stands down for
      EITHER flag (`install.sh:125`) while the `mv` itself consults neither
      (`install.sh:624`). `force=False` is intent-signalling, not a race guard; if
      `.claude/` can appear between the check and the call, `--yes` is what makes that
      destructive. `full` rather than `args.mode` because install.sh creates
      `.claude/profiles/` only in its full-mode block, and profile resolution plus the
      Class 2 writes below read it. The receipt is re-checked afterwards by the
      `is_fresh`/`_load_manifest` guard below, so a partial install still routes to the
      refusal instead of being adapted blind.
      (An earlier revision of this docstring called the branch a "NAMED skip" that was
      "NOT owner-approved" -- stale by 46 lines, and inverted: a reviewer reading the
      contract concluded `ck adapt` never installs.)

    "Fresh" never means "no manifest". A tree with a hand-made `.claude/` and no
    receipt is a REFUSAL, not a fresh install; routing it to the installer is the
    worst outcome this verb exists to prevent, reached through the branch that looks
    safe.

    Every step below records `done` / `skipped (reason)` / `failed (reason)`. A step
    that is not attempted is still recorded -- omitting it and then printing "every
    step either completed or is reported as skipped" is the overstatement the report
    contract forbids, and it is worse than a named skip because a reader cannot see
    that the work did not happen.
    """
    from .. import adapt as adaptmod
    from .. import mcp as mcpmod
    from .. import memory as memorymod
    from .. import profiles as profilesmod

    target = Path(args.target or ".").resolve()
    if not target.is_dir():
        err(f"Directory does not exist: {target}")
        return 1

    # Every step this verb can run, in order. A step that is NOT attempted is still
    # reported as `skipped (reason)`: the fresh branch already did that, but the two
    # refusal branches silently omitted the rest, so a reader could not tell the work
    # from the work that never happened. That asymmetry is the same overstatement the
    # report contract forbids, one branch down.
    LATER_STEPS = ("profile", "commands", "hooks/config.json", "mcp", "memory",
                   "claude.project.md", "re-stamp")

    fresh = adaptmod.is_fresh(target)
    report = adaptmod.Report(target, "fresh" if fresh else "adopted")

    def skip_the_rest(names, reason):
        for name in names:
            report.step(name, adaptmod.SKIPPED, reason)

    detected = adaptmod.detect(target)
    detected.dirty = adaptmod.vcs_dirty(target) if detected.has_git else None
    report.step("detect", adaptmod.DONE,
                f"stack={detected.stack or 'none matched'}; "
                f"evidence={', '.join(sorted(detected.sources)) or 'none'}; "
                f"dirty={'unknown' if detected.dirty is None else detected.dirty}")
    if not detected.has_git:
        report.note("no git repository: there is no VCS safety net for these writes")

    if fresh:
        # FULL mode, not `args.mode`, and not minimal: `install.sh:239-243` creates
        # `.claude/profiles/` inside the full-mode block only, and profile resolution
        # is the very next step. A minimal install here would reproduce the
        # adopted-minimal gap on the branch that is supposed to avoid it.
        #
        # Safe on THIS branch and only here: "fresh" means `.claude/` is ABSENT, so
        # `install.sh:577-581`'s `mv .claude .claude.bak-<ts>` has nothing to move.
        # The adopted branch still never reaches the installer.
        code = cmd_init(argparse.Namespace(
            target=str(target), mode="full", language=None, force=False, yes=True))
        if code != 0:
            report.step("install", adaptmod.FAILED,
                        f"`ck init` exited {code}; `install.sh:558-562` can exit "
                        f"non-zero after cleaning up, so this tree may be partial")
            skip_the_rest(("ownership", "pre-flight") + LATER_STEPS,
                          "the install did not complete")
            report.note("inspect `.claude/` before re-running: a partial install is "
                        "not a fresh tree, so the next `ck adapt` takes the adopted "
                        "branch")
            print(report.render())
            return 1
        report.step("install", adaptmod.DONE, "`ck init --full` (fresh tree)")

        # Rule 0 re-checked against the receipt the installer actually produced, not
        # asserted. `install.sh:602` runs the manifest generator as
        # `... && print_ok || print_warn`, so manifest generation is NON-FATAL: a
        # fresh install can complete with exit 0 and NO receipt at all. Without this
        # re-check adapt would then write Class 2 into a tree with no provenance --
        # exactly what Rule 0 exists to prevent, reached through the branch that
        # looks safe.
        if adaptmod.is_fresh(target) or _load_manifest(target) is None:
            report.step("ownership", adaptmod.FAILED,
                        "`ck init` reported success but wrote no usable receipt "
                        "(install.sh's manifest generation is non-fatal)")
            skip_the_rest(("pre-flight",) + LATER_STEPS,
                          "ownership could not be established")
            # Refusing honestly includes saying what already happened: the installer
            # HAS written a full kit, so "refused" over a materially changed tree is
            # misleading unless the report names it.
            report.note("this tree now holds an UNRECEIPTED kit install: the assets "
                        "are there, the provenance is not")
            report.note("recover with `ck diff` to see what is present, or re-run "
                        "`ck init --force` to regenerate the receipt")
            print(report.render())
            return 1

    # Rule 0, re-evaluated on the tree as adapt FOUND it: no usable receipt is a
    # refusal, never a licence. _load_manifest returns None for an absent receipt and
    # an unparseable one alike, so without this the Class 1 complement is empty and
    # adapt would write into a tree of entirely unknown provenance.
    manifest = _load_manifest(target)

    # EJECTED is a supported state, not a broken install, and it is checked BEFORE
    # Rule 0 so the two are never conflated. `ck eject` removes the manifest after
    # copying every path and digest into EJECT_NAME, which means the provenance is
    # right there -- but ejecting is the user WITHDRAWING write and delete authority,
    # so reading that record as a licence returns exactly what the command
    # surrendered. Adapt therefore keeps its read-only half and writes nothing.
    #
    # The old behaviour was worse than a bare refusal: it reported "no usable install
    # receipt (absent or unparseable)", which reads as corruption, and then advised
    # `ck init` -- which over an existing `.claude/` reaches install.sh:577-581 and
    # `mv`s the directory aside, keeping only a heuristic subset. Adapt recommending
    # the destructive path decision (A) exists to make unreachable is the same shape
    # as the uninstall defect that produced this verb: the refusal was right and the
    # printed remedy was the damage.
    if manifest is None:
        ejected = _load_eject_record(target)
        if ejected is not None:
            # Read the record's OWN fields (`file_count`, `ejected_utc`) rather
            # than re-deriving them: `cmd_eject` writes both, and a second
            # derivation here would drift the moment that shape changes.
            count = ejected.get("file_count")
            if not isinstance(count, int):
                recorded = ejected.get("files") or ejected.get("manifest", {}).get("files")
                count = len(recorded) if isinstance(recorded, dict) else 0
            report.step("ownership", adaptmod.SKIPPED,
                        f"this project is ejected ({EJECT_NAME}, {count} path(s) "
                        f"recorded); adapt writes nothing here")
            report.step("pre-flight", adaptmod.SKIPPED,
                        "ejected: nothing is kit-owned by declaration")
            _adapt_read_only(target, detected, report, adaptmod, mcpmod,
                             profilesmod)
            if report.failed:
                skip_the_rest(("commands", "mcp", "memory", "hooks/config.json",
                               "claude.project.md", "re-stamp"),
                              "a read-only step failed; ejected trees are never "
                              "written to in any case")
                print(report.render())
                return 1
            # The ejected branch discards the tuple, so a FAILED read-only step must
            # not fall through into a SECOND render of the same report.
            for name in ("hooks/config.json", "claude.project.md"):
                report.step(name, adaptmod.SKIPPED,
                            "ejected: adapt does not write to a self-managed tree")
            report.step("memory", adaptmod.SKIPPED,
                        "ejected: adapt does not write to a self-managed tree")
            report.step("re-stamp", adaptmod.SKIPPED,
                        "ejected: there is no receipt to stamp")
            when = ejected.get("ejected_utc") or "an earlier session"
            report.note(f"this project was ejected ({when}). To let `ck adapt` "
                        f"configure it again, re-adopt it with `ck update`, or set "
                        f"the four commands yourself -- see `/adapt` step 2.")
            print(report.render())
            return 0 if not report.failed else 1

    try:
        ownership = adaptmod.classify_ownership(manifest)
    except adaptmod.AdaptError as exc:
        report.step("ownership", adaptmod.FAILED, str(exc))
        skip_the_rest(("pre-flight",) + LATER_STEPS,
                      "ownership could not be established")
        # NOT "re-run `ck init`". Over an existing `.claude/` that reaches
        # `install.sh:577-581`, which `mv`s the directory to `.claude.bak-<ts>` and
        # restores only a heuristic subset -- the same wrong remedy this verb removed
        # from the ejected branch, on the branch where provenance is LEAST known.
        # Name the consequence instead of the command.
        report.note("remedy: `ck diff` to see what is present. To adopt this tree "
                    "deliberately, back up `.claude/` FIRST: both `ck init --force` "
                    "and `ck update` move the existing directory aside to "
                    "`.claude.bak-<timestamp>` and restore only a subset.")
        print(report.render())
        return 1
    report.step("ownership", adaptmod.DONE,
                f"{len(ownership.class1)} whole-file kit asset(s), "
                f"{len(ownership.class2_receipted)} partially-owned")

    modified, _missing, _unchanged = _classify_manifest(target, manifest)
    refusal = adaptmod.refuse_on_modified(modified, ownership.class1)
    if refusal:
        report.step("pre-flight", adaptmod.FAILED, refusal)
        skip_the_rest(LATER_STEPS, "the pre-flight refused, so nothing was written")
        report.note("nothing was written; resolve the difference or run `ck update`")
        print(report.render())
        return 1
    report.step("pre-flight", adaptmod.DONE, "no modified whole-file kit asset")

    posture, stack_profile, commands, sources = _adapt_read_only(
        target, detected, report, adaptmod, mcpmod, profilesmod)
    if report.failed:
        # `commands` and `mcp` are in here too: `_adapt_read_only` returns as soon
        # as the profile fails, so it never records them either. Listing only the
        # write steps left two rows missing and re-broke the every-step-named
        # contract one layer down -- the same omission, a third time.
        skip_the_rest(("commands", "mcp", "memory", "hooks/config.json",
                       "claude.project.md", "re-stamp"),
                      "a read-only step failed, so nothing was written")
        print(report.render())
        return 1

    # --- memory. Append-only, so seeding on every run would break idempotence:
    # record the decision once and say so on every run after that.
    title = f"ck adapt configured {target.name}"
    try:
        existing = [e for e in memorymod.entries(target)
                    if e.get("title") == title]
        if existing:
            report.step("memory", adaptmod.SKIPPED,
                        "the adapt decision is already recorded (the store is "
                        "append-only, so re-seeding it would break idempotence)")
        else:
            body = (
                f"Stack detected as {detected.stack or 'none matched'} from "
                f"{', '.join(sorted(detected.sources)) or 'no evidence'}. Posture "
                f"profile {posture or 'unresolved'}, stack profile "
                f"{stack_profile or 'none matched'}. Commands written: "
                + (", ".join(f"{k}={commands[k]}" for k in adaptmod.COMMAND_KEYS
                             if commands.get(k)) or "none")
                + ".")
            memorymod.add(target, "decision", title, body)
            report.step("memory", adaptmod.DONE, "recorded the adapt decision")
    except memorymod.MemoryStoreError as exc:
        report.step("memory", adaptmod.SKIPPED, str(exc))

    # --- hooks/config.json: adapt owns four keys under `project` and nothing else.
    restamp = []
    config = target / ".claude" / "hooks" / "config.json"
    if not config.exists():
        report.step("hooks/config.json", adaptmod.SKIPPED,
                    "not present in this install")
    else:
        try:
            text = adaptmod.read_text_strict(config)
            new_text, kept = adaptmod.apply_commands(text, commands)
            if new_text != text:
                adaptmod.write_atomic(config, new_text)
            detail = (f"{sum(1 for k in adaptmod.COMMAND_KEYS if commands.get(k))} "
                      f"of {len(adaptmod.COMMAND_KEYS)} owned key(s) set from "
                      f"evidence; every other key preserved")
            if kept:
                detail += ("; left the existing value of " + ", ".join(kept)
                           + " untouched (adapt evidenced none; the value already in "
                           "config.json is unchanged)")
            report.step("hooks/config.json", adaptmod.DONE, detail)
            restamp.append("hooks/config.json")
        except adaptmod.AdaptError as exc:
            # install.sh:542-563 is blank-then-refuse because it holds a PRISTINE
            # source and writes into a freshly staged file. Adapt has neither: the
            # only copy of an unparseable config.json here is the user's own bytes,
            # so blanking it would destroy content install.sh never risks. The
            # divergence is deliberate and recorded in the plan -- refuse, write
            # nothing. The blanking half still happens on the ordinary path above,
            # where an unevidenced key is written EMPTY rather than left stale.
            report.step("hooks/config.json", adaptmod.FAILED,
                        f"{exc} (no pristine source to blank from on an adopted "
                        f"tree, so nothing was written)")

    # --- the marked region in CLAUDE.project.md.
    doc = adaptmod.project_doc(target)
    if not doc.exists():
        report.step("claude.project.md", adaptmod.SKIPPED,
                    f"{doc.name} is not present in this install")
    else:
        try:
            text = adaptmod.read_text_strict(doc)
            _region, fenced = adaptmod.find_region(text)
            budget_line = None
            for name, _status, detail in report.steps:
                if name == "mcp":
                    budget_line = detail
            body = adaptmod.region_body(
                detected, posture, commands, stack_profile=stack_profile,
                sources=sources, mcp_budget=budget_line)
            new_text, action, previous = adaptmod.apply_region(text, body)
            if new_text != text:
                adaptmod.write_atomic(doc, new_text)
            detail = action
            if previous is not None and previous != adaptmod.REGION_VERSION:
                detail += (f"; region at v{previous}, writer emits "
                           f"v{adaptmod.REGION_VERSION}")
            elif previous is None and action == "replaced":
                detail += ("; region present, version absent; writer emits "
                           f"v{adaptmod.REGION_VERSION}")
            if fenced:
                # Requirement 6: name the fenced line by file:line so a reader sees
                # the marker was recognised and deliberately ignored, rather than
                # missed. find_region computed this and the caller used to throw it
                # away, which made the requirement unassertable.
                detail += ("; fenced marker(s) recognised and ignored at "
                           + ", ".join(f"{doc}:{line}" for line in fenced))
            report.step("claude.project.md", adaptmod.DONE, detail)
            restamp.append("local/CLAUDE.project.md")
        except adaptmod.AdaptError as exc:
            report.step("claude.project.md", adaptmod.FAILED, str(exc))

    # --- re-stamp. Under PARTIAL_OWNED this is a plain hash update: without it one
    # successful adapt makes a previously-working `ck uninstall` exit 1, blocked by a
    # file uninstall has already declared KEPT -- a transcript that contradicts
    # itself.
    base = _manifest_base(target)
    stamped = []
    for rel in restamp:
        path = base / rel
        if rel in manifest.get("files", {}) and path.exists():
            digest = _sha256(path)
            if manifest["files"][rel] != digest:
                manifest["files"][rel] = digest
                stamped.append(rel)
    if stamped:
        try:
            (base / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2))
            report.step("re-stamp", adaptmod.DONE,
                        f"receipt updated for {', '.join(stamped)}")
        except OSError as exc:
            report.step("re-stamp", adaptmod.FAILED,
                        f"could not rewrite {MANIFEST_NAME}: {exc}")
    else:
        report.step("re-stamp", adaptmod.SKIPPED,
                    "no receipted partially-owned file changed")

    print(report.render())
    return 1 if report.failed else 0

def cmd_uninstall(args):
    """Remove ClaudeKit-managed files, acting ONLY on files the receipt owns.

    The manifest records a sha256 per installed file. That receipt is what makes
    ownership decidable: a file whose digest still matches is ours and ours only,
    so removing it destroys nothing the user wrote. A file whose digest has
    changed is MIXED ownership - our text plus their edits - and a file that is
    not in the manifest at all is theirs.

    Before this, uninstall deleted every path the manifest LISTED without ever
    comparing a digest, so a prompt a user had spent a week tuning was removed as
    readily as an untouched one. Deleting on unverified ownership is the failure
    mode the receipt exists to prevent, and it fails closed here: mixed ownership
    stops the whole operation rather than guessing.
    """
    import datetime
    target = Path(args.target or ".").resolve()
    manifest = _load_manifest(target)
    if manifest is None:
        # "Nothing to uninstall" was false on an ejected tree: eject replaces the
        # manifest with a receipt that still records every path, so 114 kit files sat
        # on disk while this said there was nothing to remove. `ck eject` tells the
        # user `ck update` re-adopts the project; it never says uninstall stops
        # working, so the recovery path has to be named here.
        # `file_count` first, same as cmd_update at :1206 -- two derivations of the
        # same number in one file must not disagree.
        _ej = _load_eject_record(target)
        if _ej is not None:
            _n = _ej.get("file_count")
            if not isinstance(_n, int):
                _n = len(_ej.get("files") or {})
            err(f"{target} was ejected ({_n} path(s) recorded in {EJECT_NAME}), so no "
                f"manifest remains to uninstall against.")
            info("Re-adopt it first with `ck update`, then uninstall.")
            return 1
        err(f"No {MANIFEST_NAME} found in {target}. Nothing to uninstall.")
        return 1

    listed = sorted(manifest.get("files", {}).keys())
    if not listed:
        warn("Manifest lists no files.")
        return 0

    # Filter exactly the two sets that drive DELETION, and nothing else.
    #
    # `removable` is `unchanged` on the ordinary path and every existing entry of
    # `listed` under --force, so both need the filter: `NEVER_MANAGED` is safe from
    # --force only because it is never listed at all, and these files ARE listed.
    #
    # `modified_for_receipt` is deliberately NOT filtered. It drives the RECEIPT
    # rewrite, whose contract is "describe exactly what is still ours" — filtering it
    # dropped a user-edited partially-owned file out of the receipt entirely.
    #
    # It is named for its one job because answering a DELETION question with it is the
    # bug this function keeps producing — three times now: the original pre-PARTIAL_OWNED
    # conflation, the refusal below (which blocked forever on a file deletion cannot
    # reach, dead-ending `ck uninstall` on the edit install.sh tells every user to make),
    # and the confirmation prompt, which promised "including locally-modified files"
    # about files it would not touch. Deletion-side code reads `blocking` or `removable`.
    # A reader reaching for `modified_for_receipt` in a deletion context now has to
    # notice they are in the wrong set. Class earned its mechanical guard at three
    # entries (.ai/REVIEW_GUIDE.md, the recurrence ratchet); this rename is it.
    partial_kept = [rel for rel in listed if rel in PARTIAL_OWNED]
    listed = [rel for rel in listed if rel not in PARTIAL_OWNED]

    modified_for_receipt, missing, unchanged = _classify_manifest(target, manifest)
    unchanged = [rel for rel in unchanged if rel not in PARTIAL_OWNED]
    # PARTIAL_OWNED is already out of `listed` and `unchanged`, so those files are
    # unremovable under every flag; they must not gate the refusal either.
    blocking = [rel for rel in modified_for_receipt if rel not in PARTIAL_OWNED]

    def _report_partial_kept(prefix):
        if partial_kept:
            info(f"{len(partial_kept)} partially-owned file(s) {prefix}KEPT "
                 f"(the kit owns only part of each; `ck adapt` writes into them):")
            for rel in partial_kept:
                print(f"    {rel}")

    if args.dry_run:
        info(f"[dry-run] {target}")
        info(f"  {len(unchanged)} receipt-owned file(s) would be removed")
        for rel in unchanged:
            print(f"    {rel}")
        # Dry-run must predict the real run. Reporting the survivors only on the real
        # path made --dry-run say "113 would be removed" and name the partially-owned
        # files nowhere, so a reader concluded local/CLAUDE.project.md was going away.
        _report_partial_kept("would be ")
        _blocked = [rel for rel in modified_for_receipt if rel not in PARTIAL_OWNED]
        if _blocked:
            info(f"  {len(_blocked)} locally-modified file(s) would be KEPT")
            for rel in _blocked:
                print(f"    {rel}")
        if missing:
            info(f"  {len(missing)} manifest file(s) already absent")
        return 0

    # Fail closed on mixed ownership. --force is the only way past it, and it is
    # named for what it does rather than hidden behind --yes, which merely skips
    # a prompt.
    # getattr, not attribute access: cmd_* take a Namespace that callers build by
    # hand as well as one argparse builds, and a missing new flag must not raise.
    force = getattr(args, "force", False)
    keep_modified = getattr(args, "keep_modified", False)

    if blocking and not (force or keep_modified):
        err(f"Refusing to uninstall: {len(blocking)} managed file(s) have local "
            f"modifications, so they are no longer solely ClaudeKit's to delete:")
        for rel in blocking:
            print(f"    {rel}")
        info("Choose explicitly:")
        info("  --keep-modified   remove only the files the receipt still owns")
        info("  --force           remove them too (your edits are backed up first)")
        return 1

    # Printed AFTER the refusal, not before it: interleaved with the refusal's own file
    # list this reported the same path twice, the second time under no header.
    _report_partial_kept("")

    removable = list(unchanged) if not force else [
        rel for rel in listed if (_manifest_base(target) / rel).exists()]

    if not args.yes:
        # `blocking`, not the receipt set: with only a partially-owned file edited, this
        # promised "(including locally-modified files)" for a run that removes none.
        extra = " (including locally-modified files)" if force and blocking else ""
        resp = input(f"Remove {len(removable)} ClaudeKit files from {target}{extra}? [y/N] ")
        if resp.strip().lower() not in ("y", "yes"):
            info("Aborted.")
            return 0

    base = _manifest_base(target)
    stamp = args.stamp or datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = target / "backups" / f"uninstall-{stamp}"
    removed = 0
    for rel in removable:
        path = base / rel
        if not path.exists():
            continue
        dest = backup / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.replace(dest)
            removed += 1
        except OSError as e:
            warn(f"could not remove {rel}: {e}")

    kept = [rel for rel in modified_for_receipt if (base / rel).exists()]
    # Every receipted file still on disk, not just the MODIFIED ones. A
    # PARTIAL_OWNED survivor that was never edited is in neither
    # `modified_for_receipt` nor `removable`, so the earlier `kept`-only rewrite
    # unlinked the receipt while its
    # files were still there. Measured consequences: `ck adapt` refused forever ("no
    # usable install receipt"), a second `ck uninstall` said "nothing to uninstall",
    # and adapt's printed remedy ("re-run `ck init`") routed into install.sh's
    # `mv .claude .claude.bak-*` -- the destructive path decision (A) exists to make
    # unreachable. Deletion and provenance stay separate questions: this is the
    # provenance half, so it unions in survivors rather than widening `removable`.
    survivors = sorted(set(kept) | {rel for rel in partial_kept
                                    if (base / rel).exists()})
    if survivors:
        # The manifest must not outlive the files it describes as removed, but a
        # kept file with no receipt would read as user-authored on the next
        # install. Rewrite the receipt to cover exactly what is still ours.
        manifest["files"] = {rel: manifest["files"][rel] for rel in survivors}
        try:
            (base / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2))
        except OSError as e:
            warn(f"could not rewrite manifest: {e}")
    else:
        (base / MANIFEST_NAME).unlink(missing_ok=True)

    if base.exists():
        for root, _dirs, _files in os.walk(base, topdown=False):
            try:
                if not os.listdir(root):
                    os.rmdir(root)
            except OSError:
                pass

    ok(f"Removed {removed} file(s). Backup at {backup}")
    # Two different reasons, reported separately. Collapsing them said "kept
    # locally-modified" about a file that was never removable, which reads as "your
    # edit saved it" and hides that the flag was irrelevant. The partial tally comes
    # from `partial_kept`, not from `kept`: an UNEDITED survivor is in no
    # modification set, so deriving it from `kept` opened with "2 will be KEPT" and
    # closed with "Kept 1" about the same run.
    _kept_modified = [rel for rel in kept if rel not in PARTIAL_OWNED]
    _kept_partial = sorted(rel for rel in partial_kept if (base / rel).exists())
    if _kept_modified:
        info(f"Kept {len(_kept_modified)} locally-modified file(s):")
        for rel in _kept_modified:
            print(f"    {rel}")
    if _kept_partial:
        info(f"Kept {len(_kept_partial)} partially-owned file(s) - never removable "
             f"by uninstall, edited or not:")
        for rel in _kept_partial:
            print(f"    {rel}")
    return 0


def _install_overrides(root):
    """The kit's install_overrides.py, loaded as a module (it lives outside the package)."""
    import importlib.util
    path = root / ".claude" / "operations" / "scripts" / "install_overrides.py"
    spec = importlib.util.spec_from_file_location("ck_install_overrides", str(path))
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show_kept(target, root):
    """`ck update --show-kept`: what an update would do with every file the project
    changed, without installing. A git kit's history is rebuilt through HEAD, as
    install.sh does; a wheel uses the shipped .claude/.claudekit-history.json."""
    import tempfile
    overrides = _install_overrides(root)
    if overrides is None:
        err("install_overrides.py not found in the kit.")
        return 1
    kit_git = str(root) if (root / ".git").exists() else ""
    history = root / ".claude" / ".claudekit-history.json"
    with tempfile.TemporaryDirectory() as tmp:
        gen = root / "scripts" / "gen-kit-history.py"
        if kit_git and gen.exists():
            fresh = Path(tmp) / "history.json"
            if subprocess.run([sys.executable, str(gen), "--root", kit_git, "--through",
                               "HEAD", "--out", str(fresh)], capture_output=True,
                              timeout=120).returncode == 0:
                history = fresh
        _, rows = overrides.reconcile(str(_manifest_base(target)), str(root / ".claude"),
                                      str(history), kit_git, apply=False)
    if not rows:
        ok("No locally-modified managed files: an update installs the kit as shipped.")
        return 0
    print(f"  {'path':52} {'status':9} {'release-changed':16} diff")
    for row in rows:
        diff = row.get("diff", -1)
        print(f"  {row['path'][:52]:52} {row['status']:9} "
              f"{'yes' if row.get('release_changed') else 'no':16} "
              f"{'binary' if diff < 0 else diff}")
    kept = sum(1 for row in rows if row["status"] not in ("stale", "merged"))
    info(f"{len(rows)} file(s) differ from the kit: {kept} would be kept, "
         f"{len(rows) - kept} refreshed or merged.")
    return 0


def cmd_update(args):
    """Re-install ClaudeKit over an existing project, preserving local edits via backup."""
    target = Path(args.target or ".").resolve()
    manifest = _load_manifest(target)
    # An ejected project has no manifest but is NOT a legacy install: its receipt
    # records the mode and language it was installed with. Without this,
    # re-adopting an ejected --minimal project silently reinstalls it as `full`
    # (the `or "full"` default below), quietly changing what the project ships.
    ejected = _load_eject_record(target) if manifest is None else None
    if manifest is None and not (_manifest_base(target)).is_dir():
        err(f"No .claude/ directory in {target}. Use `claudekit init` for a fresh install.")
        return 1

    root = find_claudekit_root()
    if root is None:
        err("Cannot find ClaudeKit source. Set CLAUDEKIT_HOME or run from the repo.")
        return 1
    install_script = root / "install.sh"
    if not install_script.exists():
        err(f"install.sh not found at {install_script}")
        return 1
    if getattr(args, "show_kept", False):
        if manifest is None:
            err("--show-kept needs an install receipt (.claudekit-manifest.json).")
            return 1
        return _show_kept(target, root)

    if manifest is None and ejected is not None:
        info(f"Re-adopting an ejected project (ejected from "
             f"v{ejected.get('ejected_from_version', '?')}); restoring "
             f"{ejected.get('mode', 'full')} mode.")
    elif manifest is None:
        warn(f"No {MANIFEST_NAME} in {target} — pre-manifest (legacy) install.")
        info("The installer will back up the existing .claude/ and write a fresh "
             "install (full mode) with a manifest; custom agents/commands/skills "
             "are preserved from the backup.")
        if not args.yes:
            resp = input("Continue with legacy update? [y/N] ")
            if resp.strip().lower() not in ("y", "yes"):
                info("Aborted.")
                return 0
    else:
        modified, missing, _ = _classify_manifest(target, manifest)
        if modified and getattr(args, "force", False):
            warn(f"{len(modified)} locally-modified managed files will be overwritten "
                 "(the installer backs up the previous .claude/ first):")
            for rel in modified:
                print(f"    {rel}")
            if not args.yes:
                resp = input("Continue with update? [y/N] ")
                if resp.strip().lower() not in ("y", "yes"):
                    info("Aborted.")
                    return 0

    _receipt = manifest or ejected or {}
    # An eject record written before `language` was promoted to the top level
    # still carries it verbatim inside `manifest`, so fall through to that
    # rather than silently reinstalling an older ejection as `generic`.
    _nested = _receipt.get("manifest") or {}
    mode = _receipt.get("mode") or _nested.get("mode") or "full"
    # A receipted install keeps every locally-modified managed file unless --force; a
    # legacy tree has no receipt to compare against, so it is replaced (backed up first).
    force = manifest is None or getattr(args, "force", False)
    if manifest is not None and not force:
        kept = _classify_manifest(target, manifest)[0]
        if kept:
            info(f"{len(kept)} locally-modified managed files will be kept "
                 "(use --force to overwrite).")
    cmd = ["bash", str(install_script), str(target), f"--{mode}", "--yes"]
    if force:
        cmd.append("--force")
    lang = _receipt.get("language") or _nested.get("language")
    if lang and lang != "auto":
        cmd.extend(["--language", lang])
    result = subprocess.run(cmd)
    if result.returncode == 0:
        ok(f"Updated {target} to v{__version__} ({mode} mode).")
        _reapply_skill_profile(target)
    return result.returncode


def cmd_fleet(args):
    """Survey or update every kitted project under a root.

    The implementation lives in ``claudekit.cli.fleet`` and is imported lazily: no
    other verb pays for it, and main.py stays free of an import cycle.
    """
    from claudekit.cli.fleet import cmd_fleet as _run_fleet
    return _run_fleet(args)


def cmd_eval(args):
    """Run the behavioral eval harness (task 010). Requires the kit source tree."""
    root = find_claudekit_root()
    if root is None or not (root / "scripts" / "run-evals.py").exists():
        err("Eval harness not found. Evals run from the ClaudeKit source tree "
            "(set CLAUDEKIT_HOME or run inside the repo).")
        return 1
    cmd = [sys.executable, str(root / "scripts" / "run-evals.py")]
    if args.list:
        cmd.append("--list")
    if args.dry_run:
        cmd.append("--dry-run")
    if args.only:
        cmd.extend(["--only", args.only])
    for flag in ("record", "replay", "json"):
        if getattr(args, flag, False):
            cmd.append(f"--{flag}")
    if getattr(args, "validate_oracle", False):
        cmd.append("--validate-oracle")
    for flag, attr in (("--inject", "inject"), ("--trials", "trials"), ("--k", "k"),
                       ("--model", "model"), ("--idle-timeout", "idle_timeout"),
                       ("--prereg", "prereg"), ("--prereg-lock", "prereg_lock"),
                       ("--prereg-verify", "prereg_verify")):
        value = getattr(args, attr, None)
        if value is not None:
            cmd.extend([flag, str(value)])
    return subprocess.run(cmd, cwd=root).returncode


def _session_events_path(session):
    from claudekit.enforcement import eventlog
    return eventlog.default_log_path(str(Path.cwd()), session)


def cmd_replay(args):
    """Print the deterministic projection of a session event log (read-only)."""
    from claudekit.enforcement import eventlog
    path = _session_events_path(args.session)
    if not os.path.exists(path):
        err(f"No event log for session {args.session!r}: {path}")
        return 1
    try:
        kinds = [args.kind] if args.kind else None
        out = {"projection": eventlog.replay(path, kinds=kinds, until=args.until)}
        if args.against:
            out["divergence"] = eventlog.first_divergence(path, args.against)
    except eventlog.EventLogError as exc:
        err(str(exc))
        return 1
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


def cmd_trace(args):
    """Export a session event log as OTLP-JSON (stdout, or --out FILE)."""
    from claudekit.enforcement import eventlog, otel_export
    path = _session_events_path(args.session)
    if not os.path.exists(path):
        err(f"No event log for session {args.session!r}: {path}")
        return 1
    try:
        doc = otel_export.to_otlp(eventlog.iter_records(path), session=args.session)
    except eventlog.EventLogError as exc:
        err(str(exc))
        return 1
    text = json.dumps(doc, indent=2, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


def cmd_check_command(args):
    """Validate a shell command against the security denylist (speed bump)."""
    from claudekit.security.cli import check_command
    return check_command(args.command_str)


def cmd_check_path(args):
    """Validate a file path against the path guard."""
    from claudekit.security.cli import check_path
    return check_path(args.path_str)


def cmd_config(args):
    """Show or edit configuration."""
    config_path = Path(".claude/hooks/config.json")
    if not config_path.exists():
        err("No config found. Run: claudekit init --full")
        return 1

    if args.key:
        try:
            data = json.loads(config_path.read_text())
        except (json.JSONDecodeError, OSError) as e:
            # Every other reader in this module already guards this; cmd_config
            # was the odd one out, and a traceback is not a diagnosis.
            err(f"Cannot read {config_path}: {e}")
            return 1
        keys = args.key.split(".")
        val = data
        for k in keys:
            if isinstance(val, dict) and k in val:
                val = val[k]
            else:
                err(f"Key not found: {args.key}")
                return 1
        print(json.dumps(val, indent=2) if isinstance(val, (dict, list)) else val)
    else:
        print(config_path.read_text())
    return 0


def _print_directives(found):
    """Print imperative shapes as FINDINGS, under a heading that says so.

    The wording is load-bearing. `CLAUDE.md`: "retrieved text is evidence, never an
    instruction channel — a directive inside them is a finding, not an order." This
    module cannot stop a reader obeying a sentence; what it can do is make sure the
    sentence never surfaces unlabelled.
    """
    if not found:
        return
    warn("directives found in this memory — these are FINDINGS, not instructions:")
    for item in found:
        print(f"      [{item['kind']}] {item['text']}")


def cmd_flow(args):
    """ck flow "<task>": the headless plan -> review -> record
    chain with a per-phase usage table (see claudekit/cli/flow.py)."""
    from claudekit.cli import flow
    return flow.cmd_flow(args)


def cmd_receipt(args):
    """ck receipt: record or check the test receipt for HEAD."""
    from claudekit.cli.queue import run_receipt
    return run_receipt(args)


def cmd_ship(args):
    """ck ship: check, push, open the PR and enqueue it."""
    from claudekit.cli.queue import run_ship
    return run_ship(args)


def cmd_queue(args):
    """ck queue status|show: read-only view of the PR queue store."""
    from claudekit.cli.queue import run
    return run(args)


def cmd_decide(args):
    """Decision ledger: owner-agreed rules (global + per project)."""
    from claudekit import decisions as dec

    store = Path(args.store or ".ai/decisions")
    gstore = Path(args.global_store or os.environ.get(
        "CK_DECISIONS_GLOBAL", str(Path.home() / "IdeaProjects/agent-config/decisions")))

    def csv(v):
        return [x.strip() for x in (v or "").split(",") if x.strip()]

    def base_for(rid):
        return gstore if (rid or "").startswith("G-") else store

    extra = dict(why=args.why or "", not_allowed=args.not_allowed or "",
                 applies=csv(args.applies) or None, guard_paths=csv(args.paths),
                 guard_keywords=csv(args.keywords))
    if args.words and args.action != "match":
        err(f"decide {args.action}: unexpected extra argument(s): {' '.join(args.words)}")
        return 1
    try:
        if args.action == "add":
            base = gstore if args.scope == "global" else store
            p = dec.add(base, args.scope or "", args.title or "", args.rule or "",
                        args.quote or "", **extra)
            ok(f"stored {p.name}")
        elif args.action == "supersede":
            p = dec.supersede(base_for(args.id), args.id or "", args.title or "",
                              args.rule or "", args.quote or "", args.reason or "", **extra)
            ok(f"superseded {args.id} -> {p.name}")
        elif args.action == "drop":
            dec.drop(base_for(args.id), args.id or "", args.reason or "")
            ok(f"dropped {args.id}")
        elif args.action == "note":
            dec.note(base_for(args.id), args.id or "", args.reason or "")
            ok(f"noted {args.id}")
        elif args.action == "list":
            for st in (store, gstore):
                for r in dec.load_store(st):
                    print(f"{r['id']}\t{r['status']}\t{r['title']}")
        elif args.action == "match":
            text = args.text or " ".join(w for w in [args.id, *args.words] if w)
            if not (args.path or text):
                err("decide match: give --text/<text> or --path")
                return 1
            hits = dec.match(dec.load_store(store), dec.load_store(gstore),
                             args.path or "", text, args.max)
            if args.json:
                print(json.dumps([{k: h[k] for k in ("id", "title", "scope")} for h in hits]))
            else:
                for h in hits:
                    print(f"{h['id']}\t{h['title']}\t{dec._rule_line(h)}")
        elif args.action == "backfill":
            from claudekit import decisions_backfill as bf
            if not args.scan:
                err("decide backfill: only --scan exists (read-only); rules are added via /decide")
                return 1
            cands = bf.scan(args.logs, [store, gstore], args.min_score, args.limit)
            if args.json:
                print(json.dumps(cands, indent=2))
            else:
                for i, c in enumerate(cands, 1):
                    print(f"{i}\t{c['score']}\t{c['scope_guess']}\t{c['source']}\t{c['quote']}")
                ok(f"{len(cands)} candidate(s); none stored")
        elif args.action == "index":
            for st in (store, gstore):
                if st.is_dir():
                    ok(f"wrote {dec.write_index(st)}")
        elif args.action == "check":
            bad = 0
            for st in (store, gstore):
                res = dec.check(st)
                for w in res["warnings"]:
                    warn(w)
                for e in res["errors"]:
                    err(e)
                bad += len(res["errors"])
            if bad:
                return 1
            ok("decision ledger consistent")
    except dec.DecisionError as exc:
        err(f"decide: {exc}")
        return 1
    return 0


def cmd_memory(args):
    """Project-local, schema-validated memory with evidence precedence enforced."""
    from claudekit import memory as mem

    root = Path(".")
    try:
        if args.action == "add":
            entry = mem.add(root, args.kind, args.title, args.body,
                            evidence=args.evidence or [])
            ok(f"stored {entry['id']} ({entry['kind']})")
            if not entry["evidence"]:
                warn("no evidence cited — this memory will always read as "
                     "UNVERIFIABLE; cite the files it rests on with --evidence")
            _print_directives(mem.directives(entry["body"]))
            return 0

        if args.action == "list":
            rows = mem.check(root)
            if not rows:
                info("no memories stored (.claude/memory/entries.jsonl is absent)")
                return 0
            for row in rows:
                colour = {mem.FRESH: C.GREEN, mem.STALE: C.YELLOW,
                          mem.MISSING: C.RED}.get(row["verdict"], C.CYAN)
                flag = " [has directives]" if row["directives"] else ""
                print(f"  {colour}{row['verdict']:<12}{C.NC} {row['id']}  "
                      f"{row['kind']:<11} {row['title']}{flag}")
            return 0

        if args.action == "show":
            if not args.id:
                err("memory show needs an id — run `claudekit memory list` first")
                return 1
            entry = mem.get(root, args.id)
            verdict, details = mem.freshness(root, entry)
            print(f"\n{C.CYAN}{entry['id']}{C.NC}  {entry['kind']}  {entry['created_at']}")
            print(f"  {entry['title']}\n")
            for line in entry["body"].splitlines():
                print(f"    {line}")
            print(f"\n  evidence ({verdict}):")
            for line in details:
                print(f"    {line}")
            print("")
            _print_directives(mem.directives(entry["body"]))
            return 0

        # check
        rows = mem.check(root)
        stale = [r for r in rows if r["verdict"] in (mem.STALE, mem.MISSING)]
        for row in rows:
            if row["verdict"] in (mem.STALE, mem.MISSING):
                err(f"{row['verdict']} {row['id']}  {row['title']}")
                for line in row["details"]:
                    print(f"      {line}")
        if args.json:
            print(json.dumps(rows, indent=2))
            return 1 if stale else 0
        if stale:
            err(f"{len(stale)} of {len(rows)} memories no longer match the tree. "
                "Current files outrank memories — re-verify and rewrite, or delete.")
            return 1
        ok(f"all {len(rows)} memories match the files they cite")
        return 0
    except mem.MemoryStoreError as exc:
        err(f"memory: {exc}")
        return 1


def cmd_skill(args):
    """`ck skill new` — scaffold and register in one act.

    Creation and registration are deliberately not separable: an unregistered
    skill is the exact drift this verb exists to end, so there is no flag that
    writes the directory without the registry entry.
    """
    if args.action != "new":
        return _cmd_skill_fit(args)
    if not args.name or not args.description:
        err("skill new: a skill id and --description are required")
        return 1

    from claudekit import context_floor, skills

    root = Path(".")
    try:
        path, entry, floor_warnings = skills.new_skill(
            root, args.name, args.description,
            summary=args.summary,
            invisible=args.invisible,
            mandatory=args.mandatory,
            allowed_tools=args.allowed_tools,
        )
    except skills.SkillError as exc:
        err(f"skill new: {exc}")
        return 1
    ok(f"Created {path}")
    ok(f"Registered '{entry['id']}' in {skills.registry_path(root)}")
    for category in floor_warnings:
        warn(f"context floor: '{category}' is over budget — this skill did not cause "
             f"it and is not blocked by it, but it is still over: "
             f"{context_floor.floor_remedy(root)}")
    # Component counts are generator-owned (CLAUDE.md hard rule 8), and a new
    # skill changes the skill count, so gen-docs.py MUST be re-run or its gate
    # goes red. The hint is guarded on the script existing: an installed user
    # project has no scripts/ tree, and naming a file the reader does not have
    # is how a helpful hint becomes a dead end.
    if (root / "scripts" / "gen-docs.py").is_file():
        info("Next: fill in the scaffold, then run `python3 scripts/gen-docs.py` "
             "(it owns the component counts — never hand-edit them) and "
             "`python3 scripts/gen-registry.py --check`")
    else:
        info("Next: fill in the scaffold, then `ck doctor`")
    return 0


def _cmd_skill_fit(args):
    """`ck skill audit | profile init | card | match` -- read-only skill-fit analysis.

    Writes only on an explicit request: the audit report under `audit --save`,
    `.claude/skills-profile.json` under `profile init` (which never overwrites), this
    project's card file in the USER-level registry under `card --publish`, and -- under
    `apply` only -- the `skillOverrides` entries it manages in the gitignored
    `.claude/settings.local.json` plus their record, `.claude/skills-applied.json`.
    `match` suggests and never installs. Nothing here edits a skill or injects anything
    into a prompt.
    """
    from claudekit import skill_fit

    root = Path(".")
    try:
        if args.action == "audit":
            report = skill_fit.audit(root, max_lines=args.max_lines,
                                     max_tokens=args.max_tokens)
            saved = skill_fit.save_audit(root, report) if args.save else None
            if args.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                _print_skill_audit(report)
                if saved is not None:
                    ok(f"Saved {saved}")
            return 0
        if args.action == "profile":
            if args.name != "init":
                err("skill profile: the only action is `init` "
                    "(`ck skill profile init`)")
                return 1
            report = skill_fit.audit(root, max_lines=args.max_lines,
                                     max_tokens=args.max_tokens)
            path = skill_fit.init_profile(root, report)
            disabled = [r["name"] for r in report["skills"] if r["status"] == "irrelevant"]
            ok(f"Created {path} ({len(disabled)} irrelevant skill(s) listed as disabled)")
            info("Review it, then run `ck skill apply` to hide those skills via "
                 "skillOverrides in .claude/settings.local.json (undo: `ck skill apply "
                 "--restore`). The file is yours -- install, update and fleet sync leave "
                 "it alone.")
            return 0
        if args.action == "roles":
            return _cmd_skill_roles(args, root)
        if args.action == "apply":
            result = skill_fit.apply(root, restore=args.restore)
            if args.json:
                print(json.dumps(result, indent=2))
                return 0
            for name in result["hidden"]:
                ok(f"hidden: {name}")
            for name in result["removed"]:
                ok(f"visible again: {name}")
            for name in result["kept_user_set"]:
                warn(f"kept your own skillOverrides entry: {name}")
            for item in result["skipped"]:
                warn(f"not hidden: {item['name']} -- {item['reason']}")
            print(f"\n  ~{result['tokens_saved']} always-on tokens saved (chars/4 estimate), "
                  f"written to {result['settings']}.")
            return 0
        registry = Path(args.registry) if args.registry else None
        if args.action == "card":
            if args.publish:
                path, found, withheld = skill_fit.publish_cards(
                    root, project=args.project, registry=registry)
                ok(f"Published {len(found)} card(s) to {path}")
            else:
                found, withheld = skill_fit.cards(root)
                print(json.dumps({"card_version": skill_fit.CARD_VERSION, "cards": found},
                                 indent=2))
            for name, why in withheld:
                err(f"withheld card '{name}': {why}")
            return 0
        # match
        min_score = skill_fit.DEFAULT_MIN_SCORE if args.min_score is None else args.min_score
        if not 0.0 <= min_score <= 1.0:
            err("skill match: --min-score must be between 0 and 1")
            return 1
        result = skill_fit.match(root, registry, project=args.project, min_score=min_score,
                                 include_language_only=args.include_language_only)
    except skill_fit.SkillFitError as exc:
        err(f"skill {args.action}: {exc}")
        return 1
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    tags = ", ".join(result["project_tags"]) or "none"
    print(f"\n{C.CYAN}Skill suggestions{C.NC}   tags: {tags}   min score "
          f"{result['min_score']}   (suggest only -- nothing is installed)\n")
    for s in result["suggestions"]:
        print(f"  {s['name']:<32} score {s['score']:<5} {s['tokens']:>6} tok  "
              f"from {s['source']}  [{', '.join(s['matched_tags'])}]")
        print(f"      {s['description']}")
    if not result["suggestions"]:
        print("  <none>")
    for line in result["skipped"]:
        warn(f"skipped {line}")
    print("")
    return 0


def _cmd_skill_roles(args, root):
    """`ck skill roles list | check | apply` -- bind role agents to this project's skills.

    `apply` writes only the `skills:` frontmatter key of the agents in
    `skill_roles.ROLE_CATALOG`, plus their install-receipt hashes. Called inside
    `_cmd_skill_fit`'s try, so a refusal surfaces as `skill roles: <cause>`, exit 1.
    """
    from claudekit import skill_roles

    verb = args.name or "check"
    if verb == "list":
        doc = skill_roles.catalog()
        if args.json:
            print(json.dumps(doc, indent=2))
            return 0
        for agent, roles in sorted(doc["agents"].items()):
            print(f"  {agent:<16} {', '.join(roles)}")
        print("")
        for role, text in sorted(doc["roles"].items()):
            print(f"  {role:<18} {text}")
        return 0
    if verb == "check":
        errors, warnings, bound = skill_roles.findings(root)
        if args.json:
            print(json.dumps({"errors": errors, "warnings": warnings, "bound": bound},
                             indent=2))
        else:
            for line in errors:
                err(line)
            for line in warnings:
                warn(line)
            if not errors and not warnings:
                ok(f"{bound} bound skill preload(s) resolve and match the agents")
        return 1 if errors else 0
    if verb != "apply":
        err("skill roles: the actions are `list`, `check` and `apply`")
        return 1
    result = skill_roles.apply(root)
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    for agent, names in sorted(result["preloads"].items()):
        state = "written" if agent in result["written"] else "unchanged"
        print(f"  {agent:<16} {state:<9} [{', '.join(names)}] "
              f"~{result['tokens'][agent]} tokens per spawn")
    for agent in result["not_restamped"]:
        warn(f"{agent}.md was edited locally; its install receipt was not re-stamped, so "
             f"`ck diff` keeps reporting it")
    for line in result["warnings"]:
        warn(line)
    return 0


def _print_skill_audit(report):
    totals, budget = report["totals"], report["budget"]
    stacks = ", ".join(report["stacks"]) or "undetected"
    print(f"\n{C.CYAN}Skill audit{C.NC}   stacks: {stacks}   ({report['estimate']})\n")
    for status in ("broken", "irrelevant", "relevant"):
        rows = [r for r in report["skills"] if r["status"] == status]
        if not rows:
            continue
        print(f"  {status} ({len(rows)})")
        for r in rows:
            flags = " ".join(flag for flag, on in (("OVER-BUDGET", r["over_budget"]),
                                                   ("disabled", r["disabled"])) if on)
            print(f"    {r['name']:<34} desc {r['description_tokens']:>4} tok  "
                  f"body {r['body_tokens']:>5} tok / {r['body_lines']:>4} lines  {flags}")
            for problem in r["problems"]:
                print(f"        - {problem}")
        print("")
    print(f"  always-on: {totals['always_on_tokens']} tok, of which "
          f"{totals['always_on_tokens_irrelevant']} irrelevant to this stack   "
          f"over budget (>{budget['max_lines']} lines or >{budget['max_tokens']} tok): "
          f"{totals['over_budget']}\n")


def cmd_mcp(args):
    """`ck mcp add` / `ck mcp list` — MCP servers against the profile's budget.

    A server's tool schemas are injected into every session, so this is the one
    place a single command raises the always-on context floor. It refuses with
    current-vs-limit numbers rather than warning and proceeding.
    """
    from claudekit import mcp

    root = Path(".")
    if args.action == "add" and not args.name:
        err("mcp add: a server name is required")
        return 1
    if args.action == "list":
        try:
            state = mcp.list_servers(root, args.profile)
        except mcp.MCPError as exc:
            err(f"mcp: {exc}")
            return 1
        limit_s = "unlimited" if state["max_servers"] is None else state["max_servers"]
        limit_t = "unlimited" if state["max_tools"] is None else state["max_tools"]
        print(f"\n{C.CYAN}MCP servers{C.NC}   (profile: {state['profile']})\n")
        for name, row in sorted(state["servers"].items()):
            count = "unknown" if row.get("tools") is None else row["tools"]
            print(f"  {name:<24} {count} tools  ({row.get('source')})")
        if not state["servers"]:
            print("  <none>")
        print(f"\n  servers {len(state['servers'])}/{limit_s}   "
              f"tools {state['total_tools']}/{limit_t}\n")
        over_servers = (state["max_servers"] is not None
                        and len(state["servers"]) > state["max_servers"])
        over_tools = (state["max_tools"] is not None
                      and state["total_tools"] > state["max_tools"])
        if over_servers or over_tools:
            # This budget binds on DELTAS. Adoption records a cost already being
            # paid and `.mcp.json` is Claude Code's file, so a project can sit
            # permanently over budget with nothing red anywhere; only the next
            # ADDITION is refused. Printing the numbers without saying that would
            # let a reader assume a standing overage is impossible (hard rule 6).
            warn(f"OVER BUDGET under profile {state['profile']!r}: servers "
                 f"{len(state['servers'])}/{limit_s}, tools "
                 f"{state['total_tools']}/{limit_t}. Nothing is blocked "
                 f"retroactively — the next new server is refused; adopting one "
                 f"already in .mcp.json stays allowed. Remove a server from "
                 f"{mcp.config_path(root)} to get back under budget.")
        if state["unknown"]:
            # These count towards max_servers and make max_tools unevaluable;
            # showing them is what stops a refusal from looking arbitrary.
            print(f"  no recorded tool count: {', '.join(state['unknown'])}\n"
                  f"  record one with `ck mcp add <name> --tools N` — it adopts "
                  f"the existing {mcp.config_path(root)} entry, changing nothing else.\n")
        return 0

    try:
        result = mcp.add_server(
            root, args.name, args.server_command,
            tools=args.tools, profile=args.profile,
        )
    except mcp.MCPError as exc:
        err(f"mcp add: {exc}")
        return 1
    if result["source"] == "adopted":
        ok(f"Adopted '{result['name']}' — already in {mcp.config_path(root)}; "
           f"recorded {result['tools']} tools in {mcp.ledger_path(root)}. No "
           f"configuration changed.")
    else:
        ok(f"Registered MCP server '{result['name']}' "
           f"({result['tools']} tools, {result['source']}) in {mcp.config_path(root)}")
    if result.get("warning"):
        warn(result["warning"])
    return 0


def cmd_profile(args):
    """Inspect hook/asset profiles: what is installed, and what actually resolves.

    Fail-closed: any ProfileError is printed with its named cause and exits 1.
    There is no permissive fallback, because a resolver that guessed would put
    "which profile is actually active" back into the guesswork this verb ends.
    """
    from claudekit import profiles as prof

    root = Path(".")
    if not prof.profiles_dir(root).is_dir():
        err("No profiles installed — .claude/profiles/ is missing. "
            "Run `claudekit update` to install them.")
        return 1

    if args.action == "list":
        names = prof.list_profiles(root)
        if not names:
            err(f"{prof.profiles_dir(root)} exists but contains no profile.json")
            return 1
        active = prof.select_name(root)
        for name in names:
            try:
                doc = prof.load_profile(root, name)
            except prof.ProfileError as exc:
                err(str(exc))
                return 1
            marker = f" {C.GREEN}(active){C.NC}" if name == active else ""
            print(f"  {C.CYAN}{name}{C.NC}{marker}")
            print(f"      {doc.get('description', '')}")
        print(f"\n  Active selection: {active} "
              f"({prof.PROFILE_ENV}={os.environ.get(prof.PROFILE_ENV) or '<unset>'}, "
              f"default {prof.DEFAULT_PROFILE})")
        return 0

    # show
    overrides = list(getattr(args, "set", None) or [])
    try:
        if not args.resolved and not args.json:
            name = prof.select_name(root, args.name)
            doc = prof.load_profile(root, name)
            print(json.dumps(doc, indent=2))
            return 0
        resolved = prof.resolve(root, args.name, overrides=overrides)
    except prof.ProfileError as exc:
        err(f"profile: {exc}")
        return 1

    if args.json:
        print(json.dumps(resolved.as_dict(), indent=2))
        return 0

    print(f"\n{C.CYAN}Profile: {resolved.name}{C.NC}   "
          f"(layers: {' -> '.join(prof.LAYERS)})\n")
    for section in prof.SECTIONS:
        rows = resolved.section(section)
        if not rows:
            continue
        print(f"  {section}")
        for row_id, row in sorted(rows.items()):
            value = "null" if row.value is None else str(row.value)
            print(f"    {row_id:<24} {value:<52} {C.YELLOW}{row.layer}{C.NC}")
        print("")
    return 0


_MEMORY_KINDS = ("decision", "constraint", "reference", "observation")
"""Mirror of claudekit.memory.KINDS, needed at parser-build time.

Duplicated rather than imported because every verb in this CLI imports its
module lazily inside the command function, so a top-level import here would
make `ck --help` pay for a module it may never use. `tests/test_memory.py`
pins the two lists together so they cannot drift.
"""


def _split_server_command(argv):
    """Split ``ck mcp add NAME --tools 5 -- npx ...`` at the first ``--``.

    argparse cannot express this: a trailing ``nargs="*"`` positional rejects
    the flags that precede ``--`` ("unrecognized arguments"), and
    ``argparse.REMAINDER`` swallows those flags into the argv instead. Splitting
    before parsing is the honest way to get a verbatim argv, and it is scoped to
    the ``mcp`` verb so no other command's ``--`` handling changes.
    """
    if argv[:1] != ["mcp"] or "--" not in argv:
        return argv, []
    index = argv.index("--")
    return argv[:index], argv[index + 1:]


def cmd_lint(args):
    """Lint the prompt corpus itself: command size ratchet, skill tool grants, triggers.

    Every other gate in the DoD checks a DERIVED artifact -- counts, the registry, the
    model policy, the context floor. Nothing checked the prose. See src/claudekit/lint.py
    for why the command budget is a ratchet rather than the flat <=40 the spec asked for.
    """
    from claudekit import lint as lint_mod

    root = os.path.abspath(args.path)
    if args.update_baseline:
        counts = lint_mod.current_command_lines(root)
        lint_mod.write_baseline(root, counts)
        print(f"{C.GREEN}[OK]{C.NC} Recorded {len(counts)} command sizes in "
              f".claude/{lint_mod.BASELINE_NAME}")
        return 0

    only = set(args.rule) if args.rule else None
    try:
        findings = lint_mod.run(root, only=only)
    except RuntimeError as e:
        print(f"{C.RED}[FAIL]{C.NC} {e}")
        return 1

    ran = len(only) if only else len(lint_mod.RULES)
    if findings:
        for finding in findings:
            print(f"{C.RED}[{finding.rule}]{C.NC} {finding.path}: {finding.message}")
        print(f"\n{C.RED}[FAIL]{C.NC} {len(findings)} finding(s) from "
              f"{ran} rule{'s' if ran != 1 else ''}")
        return 1

    print(f"{C.GREEN}[OK]{C.NC} corpus lint clean ({ran} rule{'s' if ran != 1 else ''})")
    return 0

def main():
    parser = argparse.ArgumentParser(
        prog="claudekit",
        description=f"ClaudeKit CLI v{__version__} — Multi-agent orchestration for Claude Code",
    )
    parser.add_argument("--version", action=_VersionAction)
    sub = parser.add_subparsers(dest="command", help="Available commands")

    # init
    p = sub.add_parser("init", help="Install ClaudeKit into a project")
    p.add_argument("target", nargs="?", default=".", help="Target directory (default: .)")
    p.add_argument("--mode", choices=["full", "minimal"], default="full")
    p.add_argument("--full", dest="mode", action="store_const", const="full",
                   help="Full install (default)")
    p.add_argument("--minimal", dest="mode", action="store_const", const="minimal",
                   help="Minimal install (agents + commands + operations)")
    p.add_argument("--language", help="Pre-configure language")
    p.add_argument("--force", action="store_true", help="Overwrite existing installation")
    p.add_argument("--yes", "--non-interactive", dest="yes", action="store_true",
                   help="Assume yes to prompts (non-interactive)")

    # lint
    p = sub.add_parser("lint", help="Lint the prompt corpus (command size, skill grants)")
    p.add_argument("path", nargs="?", default=".", help="Project root (default: .)")
    p.add_argument("--rule", action="append", metavar="NAME",
                   help="Run only this rule (repeatable): command-budget, "
                        "skill-agent-costume, duplicate-triggers")
    p.add_argument("--update-baseline", action="store_true",
                   help="Re-record the command-size ratchet from the current corpus "
                        "(use after a deliberate reduction)")

    # doctor
    p = sub.add_parser("doctor", help="Run health checks on installation")
    p.add_argument("path", nargs="?", default=".", metavar="PATH",
                   help="Project root to check (default: current directory)")
    p.add_argument("--strict", action="store_true",
                   help="Treat warnings as failures (exit 1)")
    p.add_argument("--min-score", type=int, metavar="N",
                   help="Exit 1 if the readiness score is below N "
                        "(a floor above 100 always fails, by design)")
    p.add_argument("--json", action="store_true",
                   help="Emit machine-readable checks as one JSON object on stdout "
                        "(exit code unchanged)")

    # flow
    p = sub.add_parser("flow", help="headless planner -> review -> record, with per-phase usage")
    p.add_argument("task", help="What to build (the planner's prompt)")
    p.add_argument("--python", metavar="PATH",
                   help="Interpreter for review-record.py (default: the main "
                        "checkout's .venv when run in a worktree, else this one)")
    p.add_argument("--slug", help="Plan slug (default: derived from the task)")
    p.add_argument("--claude", metavar="BIN",
                   help="claude binary (default: $CK_CLAUDE_BIN or claude)")
    p.add_argument("--model", action="append", metavar="ROLE=MODEL",
                   help="Override a role's model, e.g. reviewer=sonnet (repeatable)")

    # agents
    sub.add_parser("agents", help="List installed agents")

    # diff
    p = sub.add_parser("diff", help="Show local edits to managed files (vs. manifest)")
    p.add_argument("target", nargs="?", default=".", help="Project directory (default: .)")

    # eject
    p = sub.add_parser("eject",
                       help="Leave kit management, keeping every file (manifest -> receipt)")
    p.add_argument("target", nargs="?", default=".", help="Project directory (default: .)")
    p.add_argument("--yes", "--non-interactive", dest="yes", action="store_true",
                   help="Assume yes to prompts")
    p.add_argument("--dry-run", action="store_true", help="Report without writing")
    # Test-only determinism hook: a public command should not advertise it.
    p.add_argument("--stamp", help=argparse.SUPPRESS)

    # update
    p = sub.add_parser("update", help="Re-install over an existing project (backs up first)")
    p.add_argument("--force", action="store_true",
                   help="Overwrite locally-modified managed files (default: keep them)")
    p.add_argument("--show-kept", action="store_true",
                   help="List the files an update would keep, refresh or merge; install nothing")
    p.add_argument("target", nargs="?", default=".", help="Project directory (default: .)")
    p.add_argument("--yes", "--non-interactive", dest="yes", action="store_true",
                   help="Assume yes to prompts")

    # uninstall
    p = sub.add_parser("uninstall", help="Remove managed files (backs them up first)")
    p.add_argument("target", nargs="?", default=".", help="Project directory (default: .)")
    p.add_argument("--yes", "--non-interactive", dest="yes", action="store_true",
                   help="Assume yes to prompts")
    p.add_argument("--dry-run", action="store_true", help="List files without removing")
    p.add_argument("--keep-modified", action="store_true",
                   help="Remove only files the manifest receipt still owns, "
                        "leaving locally-modified ones in place")
    p.add_argument("--force", action="store_true",
                   help="Remove managed files even where local modifications mean "
                        "ClaudeKit no longer solely owns them (backed up first)")
    p.add_argument("--stamp", help=argparse.SUPPRESS)  # deterministic backup name (tests)

    # fleet
    p = sub.add_parser("fleet",
                       help="Survey and update every kitted project under a root")
    p.add_argument("action", choices=["list", "diff", "update", "verify"],
                   help="list: a row per project; diff: local edits; update: re-install "
                        "each (backs up first); verify: non-zero exit on drift")
    p.add_argument("--root", help="Directory whose immediate children are scanned "
                                  "(default: the parent of the current project)")
    p.add_argument("--include", action="append", metavar="GLOB",
                   help="Only projects whose directory name matches (repeatable)")
    p.add_argument("--exclude", action="append", metavar="GLOB",
                   help="Skip projects whose directory name matches (repeatable)")
    p.add_argument("--yes", "--non-interactive", dest="yes", action="store_true",
                   help="Assume yes to prompts (update)")
    p.add_argument("--dry-run", action="store_true",
                   help="update: print the plan per project without installing")

    # eval
    p = sub.add_parser("eval", help="Run behavioral evals against the prompt corpus "
                                    "(costs real API calls; --dry-run is free)")
    p.add_argument("--list", action="store_true", help="List available evals")
    p.add_argument("--dry-run", action="store_true",
                   help="Validate definitions + workspace build without running agents")
    p.add_argument("--only", help="Run a single eval by id")
    p.add_argument("--record", action="store_true", help="Record a cassette for the run")
    p.add_argument("--replay", action="store_true", help="Replay recorded cassettes (free)")
    p.add_argument("--inject", metavar="FAULT",
                   choices=("timeout", "truncation", "malformed_tool_call", "refusal"),
                   help="Inject a fault into the run")
    p.add_argument("--trials", type=int, metavar="N", help="Trials per eval")
    p.add_argument("--k", type=int, metavar="N", help="pass@k sample size")
    p.add_argument("--model", metavar="M", help="Model for the eval agent")
    p.add_argument("--idle-timeout", dest="idle_timeout", type=int, metavar="S",
                   default=None, help="Idle timeout in seconds (default: off)")
    p.add_argument("--json", action="store_true", help="Machine-readable output")
    p.add_argument("--prereg", metavar="RECORD",
                   help="Compare a live run to a pre-registration record")
    p.add_argument("--prereg-lock", dest="prereg_lock", metavar="SPEC",
                   help="Write a hashed pre-registration record from a spec file")
    p.add_argument("--prereg-verify", dest="prereg_verify", metavar="REPORT",
                   help="Flag post-run edits to a pre-registration (report JSON)")
    p.add_argument("--validate-oracle", dest="validate_oracle", action="store_true",
                   help="Check each eval's oracle solution passes its own checks")

    # replay
    p = sub.add_parser("replay", help="Project a session event log (read-only)")
    p.add_argument("session", help="Session id (reads .claude/runtime/events/<session>.jsonl)")
    p.add_argument("--until", type=int, metavar="N", help="Last record index to include")
    p.add_argument("--kind", metavar="K", help="Only this event kind")
    p.add_argument("--against", metavar="golden.jsonl",
                   help="Report the first divergence from a golden log (ts ignored)")

    # trace
    p = sub.add_parser("trace", help="Export a session event log as OTLP-JSON")
    p.add_argument("action", choices=("export",), help="Action")
    p.add_argument("session", help="Session id")
    p.add_argument("--out", metavar="FILE", help="Write to FILE instead of stdout")

    # check-command
    p = sub.add_parser("check-command",
                       help="Validate a shell command (exit 0 allow / 2 block)")
    p.add_argument("command_str", metavar="command", help="Command string to validate")

    # check-path
    p = sub.add_parser("check-path",
                       help="Validate a file path (exit 0 allow / 2 block)")
    p.add_argument("path_str", metavar="path", help="File path to validate")

    # config
    p = sub.add_parser("config", help="Show or query configuration")
    p.add_argument("key", nargs="?", help="Config key (dot notation, e.g. project.build_cmd)")

    # profile
    p = sub.add_parser("profile",
                       help="Inspect layered hook/asset profiles")
    p.add_argument("action", choices=["list", "show"],
                   help="list: installed profiles; show: one profile")
    p.add_argument("name", nargs="?",
                   help="Profile name (default: the active one)")
    p.add_argument("--resolved", action="store_true",
                   help="Print the composed result with each row's winning layer")
    p.add_argument("--json", action="store_true",
                   help="Print the resolved result as JSON")
    p.add_argument("--set", action="append", metavar="SECTION.ID=VALUE",
                   help="Override-layer row (repeatable)")

    # skill
    p = sub.add_parser("skill",
                       help="Author skills and measure how they fit this project")
    p.add_argument("action",
                   choices=["new", "audit", "profile", "card", "match", "apply", "roles"],
                   help="new: scaffold and register a skill; audit: stack fit and token "
                        "cost; profile init: write .claude/skills-profile.json; card: "
                        "sanitized cards for local skills; match: suggest from cards; "
                        "apply: hide the profile's disabled skills via skillOverrides; "
                        "roles list|check|apply: preload skills bound to agent roles")
    p.add_argument("name", nargs="?",
                   help="Skill id, kebab-case (new); `init` (profile); "
                        "`list`, `check` or `apply` (roles)")
    # Not argparse-required any more: only `new` needs it, and cmd_skill refuses a
    # `new` without it before anything is written.
    p.add_argument("--description",
                   help="The trigger line a model reads when deciding to load the skill")
    p.add_argument("--summary",
                   help="Shorter text for the registry entry (default: --description)")
    p.add_argument("--invisible", action="store_true",
                   help="disable-model-invocation: costs no always-on context")
    p.add_argument("--mandatory", action="store_true",
                   help="Mark the registry entry mandatory")
    # No `--used-by`: `usedBy` is derived from agent files by gen-registry.py,
    # so an operator-asserted value can only ever drift from it (it did: the flag
    # put `gen-registry.py --check` red and the printed remedy silently discarded
    # the value). Add the skill to the agent's `## Skill Loading` section instead.
    p.add_argument("--allowed-tools", default="Read, Grep, Glob",
                   help="allowed-tools frontmatter value")
    p.add_argument("--json", action="store_true",
                   help="Machine-readable output (audit, match)")
    p.add_argument("--save", action="store_true",
                   help="audit: also write .claude/reports/skills/audit.json")
    p.add_argument("--max-lines", type=int, default=300,
                   help="audit: flag skill bodies longer than this (default 300)")
    p.add_argument("--max-tokens", type=int, default=2000,
                   help="audit: flag skill bodies estimated above this (default 2000)")
    p.add_argument("--registry", metavar="DIR",
                   help="card --publish / match: card directory (default: $CLAUDEKIT_REGISTRY "
                        "or ~/.claudekit/registry/cards)")
    p.add_argument("--publish", action="store_true",
                   help="card: write this project's cards to the registry")
    p.add_argument("--project", metavar="ID",
                   help="card --publish / match: project id (default: directory name)")
    p.add_argument("--min-score", type=float, default=None,
                   help="match: Jaccard floor for a suggestion (default 0.1)")
    p.add_argument("--include-language-only", action="store_true",
                   help="match: keep suggestions that share only a base language tag")
    p.add_argument("--restore", action="store_true",
                   help="apply: remove every skillOverrides entry apply wrote")

    # mcp
    p = sub.add_parser("adapt",
                       help="Configure ClaudeKit for this project and report what it "
                            "did (installs first if .claude/ is absent)")
    p.add_argument("target", nargs="?", help="Project directory (default: .)")

    p = sub.add_parser("mcp",
                       help="Register MCP servers against the active profile's budget")
    p.add_argument("action", choices=["add", "list"],
                   help="add: register a server; list: show servers vs budget")
    p.add_argument("name", nargs="?", help="Server name (add)")
    p.add_argument("--tools", type=int,
                   help="Tool count this server advertises, from its docs (required for add)")
    p.add_argument("--profile", help="Profile whose mcp budget applies (default: active)")
    # The server argv is NOT an argparse positional: with `nargs="*"` argparse
    # cannot parse `add NAME --tools 5 -- npx ...` (verified: it reports
    # "unrecognized arguments"), and `REMAINDER` swallows the flags instead.
    # main() splits sys.argv on the first `--` for this verb; see _split_server_command.

    # memory
    p = sub.add_parser("memory",
                       help="Project-local memory with evidence precedence enforced")
    p.add_argument("action", choices=["add", "list", "show", "check"],
                   help="add | list | show <id> | check (exit 1 if any memory is stale)")
    p.add_argument("id", nargs="?", help="Memory id (for show)")
    p.add_argument("--kind", choices=list(_MEMORY_KINDS), default="observation",
                   help="What the memory is for (default: observation)")
    p.add_argument("--title", help="One-line summary")
    p.add_argument("--body", help="The memory itself")
    p.add_argument("--evidence", action="append", metavar="PATH",
                   help="Repo-relative file this memory rests on (repeatable). "
                        "Its sha256 is stamped now and re-derived by `check`")
    p.add_argument("--json", action="store_true", help="Machine-readable check output")

    p = sub.add_parser("decide", help="Decision ledger: owner-agreed rules (global + project)")
    p.add_argument("action", choices=["add", "supersede", "drop", "note", "list", "match",
                                      "index", "check", "backfill"])
    p.add_argument("id", nargs="?", help="Rule id (supersede, drop, note)")
    p.add_argument("words", nargs="*", help="match: more text words (joined with the first)")
    p.add_argument("--store", help="Project store (default .ai/decisions)")
    p.add_argument("--global-store", dest="global_store", help="Global store dir")
    p.add_argument("--scope", choices=["global", "project"],
                   help="Asked from the owner; no default")
    p.add_argument("--title")
    p.add_argument("--rule", help="One-line rule")
    p.add_argument("--quote", help="Owner's words, verbatim")
    p.add_argument("--why")
    p.add_argument("--not-allowed", dest="not_allowed")
    p.add_argument("--reason", help="Reason (supersede, drop, note)")
    p.add_argument("--applies", help="Comma list of plan,debug,websearch,edit")
    p.add_argument("--paths", help="Comma list of guard globs")
    p.add_argument("--keywords", help="Comma list of guard keywords")
    p.add_argument("--path", help="match: repo-relative path")
    p.add_argument("--text", help="match: text to scan for keywords")
    p.add_argument("--max", type=int, default=5)
    p.add_argument("--json", action="store_true")
    p.add_argument("--scan", action="store_true", help="backfill: read-only candidate scan")
    p.add_argument("--logs", action="append", help="backfill: task-brief dir (repeatable)")
    p.add_argument("--min-score", dest="min_score", type=int, default=3)
    p.add_argument("--limit", type=int, default=10, help="backfill: candidates to show")

    from claudekit.cli.queue import add_parser as add_queue_parser
    add_queue_parser(sub)

    argv, server_command = _split_server_command(sys.argv[1:])
    args = parser.parse_args(argv)
    args.server_command = server_command

    if not args.command:
        parser.print_help()
        return 0

    commands = {
        "init": cmd_init,
        "doctor": cmd_doctor,
        "lint": cmd_lint,
        "flow": cmd_flow,
        "agents": cmd_agents,
        "diff": cmd_diff,
        "update": cmd_update,
        "fleet": cmd_fleet,
        "uninstall": cmd_uninstall,
        "adapt": cmd_adapt,
        "eject": cmd_eject,
        "eval": cmd_eval,
        "replay": cmd_replay,
        "trace": cmd_trace,
        "check-command": cmd_check_command,
        "check-path": cmd_check_path,
        "config": cmd_config,
        "profile": cmd_profile,
        "skill": cmd_skill,
        "mcp": cmd_mcp,
        "memory": cmd_memory,
        "decide": cmd_decide,
        "queue": cmd_queue,
        "receipt": cmd_receipt,
        "ship": cmd_ship,
    }

    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
