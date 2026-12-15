"""Rule data for the command validator: allowlist, blocklist, dangerous patterns, env and
shell-token tables. Data only; the checks live in the sibling modules."""

import re

# Commands that are always allowed in safe mode.
DEFAULT_ALLOWLIST = {
    "python", "python3", "node", "npm", "npx", "yarn", "pnpm",
    "git", "make", "cargo", "go", "dotnet", "bundle", "composer",
    "pytest", "jest", "rspec", "phpunit",
    "ruff", "mypy", "eslint", "prettier", "rubocop", "phpstan",
    "tsc", "javac", "gcc", "rustc", "swiftc",
    "docker", "kubectl",
    # Build/test/lint entry points with no non-mutating substitute: refusing them
    # ships a language template whose gate can never run. Same class as cargo /
    # dotnet / composer / bundle / npm above; none is a shell, generic exec wrapper
    # or network fetcher, and `./vendor/bin/phpunit` already passes, so "repo-local
    # script" is not a new property. `pip` is deliberately NOT here - needing it was
    # a config defect (a mutating install used as a build check), not a policy gap.
    "gradle", "gradlew", "mvn", "mvnw", "golangci-lint",
    "swift", "swiftlint", "php-cs-fixer",
    "echo", "cat", "head", "tail", "wc", "grep", "find", "ls", "test",
}
# NOTE: bash/sh/env/xargs are deliberately NOT allowlisted. Each lets a caller
# smuggle an arbitrary payload past base-command inspection
# (``bash -c 'rm -rf /'``, ``xargs rm``, ``env rm``). In safe mode they fall
# through to the "not in allowlist" rejection.

# Commands that are NEVER allowed, even in unsafe mode.
BLOCKLIST = {
    "rm", "rmdir", "dd", "mkfs", "fdisk", "mount", "umount",
    "chmod", "chown", "chgrp",
    "curl", "wget",          # network access should be explicit
    "scp", "rsync",
    "sudo", "su", "doas",
    "kill", "killall", "pkill",
    "reboot", "shutdown", "halt", "poweroff",
    "shred", "srm",
}

# Git config keys that make git run a program. Shared by the `git -c` and
# `git config` rows below.
_GIT_RISKY_KEY = (
    r'(?:alias\.|core\.(?:hookspath|sshcommand|fsmonitor|pager|editor|askpass)|'
    r'credential\.[\w.-]*helper|gpg\.(?:[\w-]+\.)?program|diff\.external|'
    r'diff\.[\w.-]+\.(?:textconv|command)|filter\.[\w.-]+\.(?:clean|smudge|process)|'
    r'merge\.[\w.-]+\.driver|sequence\.editor|pager\.[\w-]+)'
)


# Linear rows. "keyword, gap, next keyword" restarts its scan at every copy of the keyword,
# which is quadratic (cubic with two gaps): `python -c ` repeated 2000 times held the guard
# for two minutes. The rows built from these helpers start only at the start of a segment (or
# of a line) and stop at the FIRST copy of each keyword. The verdict is the same, because
# what follows the first copy includes everything that follows a later one. That holds only
# when the next token may come after ANY gap; a row whose next token must be adjacent
# (`checkout .`) cannot use _first for that keyword.
def _first(token: str, gap: str = r'[^;&|]') -> str:
    """Everything up to and including the first `token`."""
    return rf'(?:(?!{token}){gap})*{token}'


_SEG = r'(?<![^;&|])'  # start of a segment
_LINE = r'(?<!.)'  # start of a line
_GIT = _SEG + _first(r'\bgit\b')
_MAIN = r'(?:^|[\s:+])(?:refs/heads/)?(?:main|master)(?=$|[\s;&|])'
_WRITE = r'(?:>|\btee\b)'


# Whole-command dangerous patterns. Anchored/scoped so they don't fire on prose
# or legitimate arguments. Command *chaining* is handled structurally by
# segmentation below, not here.
DANGEROUS_PATTERNS = [
    (r'>\s*/dev/(?!null\b|stdout\b|stderr\b)', "redirect to a device file"),
    (r'>\s*/etc/', "redirect into /etc"),
    (r'>\s*/usr/', "redirect into /usr"),
    (r'>\s*/sys/', "redirect into /sys"),
    (r'>\s*/proc/', "redirect into /proc"),
    (r'\$\{?IFS', "IFS whitespace-evasion"),
    # eval/exec are NOT here: as whole-string regexes they fired on any bare word,
    # rejecting `bundle exec rspec`. They are shell builtins, dangerous only in
    # command position, so they are checked per segment in _validate_segment().
    # Cost of that precision, measured and accepted: `eval`/`exec` inside an
    # ARGUMENT no longer trip anything, so `python3 -c "...eval(payload)"` and
    # `git commit -m "then exec the thing"` now pass. Disclosed in CHANGELOG.
    (_SEG + _first(r'\bfind\b') + r'[^;&|]*\s-delete\b', "find -delete"),
    (r'\bfind\b[^;&|]{0,500}\s-exec(?:dir)?\b', "find -exec/-execdir"),
    (r'\bfind\b[^;&|]{0,500}\s-f(?:print0?|printf|ls)\b', "find -fprint writes a file"),
    (r'\bos\.system\s*\(', "python os.system()"),
    (r'\bsubprocess\.(?:Popen|call|run|check_output|check_call)\b', "python subprocess"),
    (r'\b__import__\s*\(', "python __import__()"),
    (r':\s*\(\s*\)\s*\{', "fork bomb"),
    # Destructive git: silently discards uncommitted work. Another session (or a
    # later round of the same task) may have unstaged accumulated changes; these
    # commands wipe them with no undo. Benign forms (branch checkout, -b,
    # restore --staged) deliberately do not match.
    (_GIT + _first(r'\breset\b') + r'[^;&|]*--hard\b',
     "git reset --hard discards uncommitted work"),
    (_GIT + _first(r'\bclean\b') + r'[^;&|]*(?:\s-[a-zA-Z]*f|\s--force\b)',
     "git clean -f deletes untracked files"),
    (_GIT + _first(r'\bcheckout\b') + r'[^;&|]*\s--\s',
     "git checkout -- overwrites uncommitted work"),
    (_GIT + r'[^;&|]*\bcheckout\b\s+\.(?:\s|$)', "git checkout . overwrites uncommitted work"),
    (_GIT + _first(r'\bstash\b') + r'[^;&|]*\b(?:drop|clear)\b',
     "git stash drop/clear destroys stashes"),
    # WS-B (B1): known-dangerous commands. Rows run via re.search on the whole
    # string (no quote stripping); anchored to keep quoted mentions allowed.
    (_GIT + _first(r'\bpush\b')
     + r'(?=[^;&|]*(?:\s--force(?![-\w])|\s-[a-zA-Z]*f[a-zA-Z]*(?=\s|$)|\s\+\S))[^;&|]*' + _MAIN,
     "force push to main/master"),
    # Remote delete of main/master: `--delete`, a short flag cluster holding `d`, or a `:main` refspec.
    (_GIT + _first(r'\bpush\b')
     + '(?:' + _first(r'\s(?:--delete(?![-\w])|-[a-zA-Z]*d[a-zA-Z]*(?=\s|$))') + r'[^;&|]*' + _MAIN
     + '|' + _first(r'\s:(?:refs/heads/)?(?:main|master)(?=$|[\s;&|])') + ')',
     "delete main/master on a remote"),
    # The second branch finds `>a>  ~/.ssh/x`, where a space follows the LAST `>`.
    (r'(?:(?<!\S)' + _first(_WRITE, r'\S')
     + '|' + _WRITE + r'(?:\s+(?:-a\s+)?|-a\s+))\S*\.(?:ssh|aws)/',
     "write into ~/.ssh or ~/.aws"),
    (_SEG + _first(_WRITE) + r'[^;&|]*authorized_keys', "write to authorized_keys"),
    (r'\bdocker\b[^;&|]{0,500}\brun\b(?:(?!\brun\b)[^;&|]){0,500}(?:--privileged\b'
     r'|(?:\s-v|\s--volume)[=\s]*/:|docker\.sock'
     r'|(?:\s-v|\s--volume)[=\s]*/(?:etc|usr|bin|sbin|lib|lib64|boot|sys|proc|root)(?=[/:\s]|$)'
     r'|--mount[^;&|]{0,500}(?:source|src)=/(?:etc|usr|bin|sbin|lib|lib64|boot|sys|proc|root)(?=[/,\s]|$)'
     r'|--pid[=\s]host\b)',
     "docker run privileged/host mount"),
    (_SEG + _first(r'\bkubectl\b') + _first(r'\bdelete\b')
     + r'[^;&|]*\s(?:ns|namespaces?)(?:\s|/|$)',
     "kubectl delete namespace"),
    # \1 runs to the LAST `publish`; the lookahead leaves no way back to an earlier one.
    (r'(?:^|[;&|]\s*)npm\b(?=([^;&|]*\bpublish\b))\1(?![^;&|]*--dry-run)', "npm publish"),
    # `\s` can be the newline although `.` cannot, hence the second branch (node too).
    (_LINE + _first(r'\bpython(?=[0-9.]*\b)', '.')
     + '(?:' + _first(r'\s-c[^\S\n]', '.') + r'|.*(?:\s-c\n|\n-c\s))'
     + r'.*(?:rmtree|os\.remove|os\.unlink|\.unlink\()',
     "python -c destructive body"),
    (_LINE + _first(r'\bnode\b', '.')
     + '(?:' + _first(r'\s-e[^\S\n]', '.') + r'|.*(?:\s-e\n|\n-e\s))'
     + r'.*(?:rmSync|rmdirSync|unlinkSync|fs\.rm\b)',
     "node -e destructive body"),
    (_SEG + _first(r'\bfind\b') + r'[^;&|]*\s-ok(?:dir)?\b', "find -ok"),
    (_GIT + _first(r'\bbranch\b')
     + '(?:' + _first(r'\s-[a-zA-Z]*D\b')
     + '|' + _first(r'\s--delete\b') + _first(r'--force\b')
     + '|' + _first(r'\s--force\b') + _first(r'--delete\b')
     + ')[^;&|]*' + _MAIN,
     "delete main/master branch"),
    # Hardening round 2 (plan-security-guard-hardening). Every gap is bounded
    # ({0,500}) so no row is super-linear on keyword-repeating input.
    (r'>\|\s*/(?:etc|usr|sys|proc)/', "clobber redirect into a system dir"),
    (r'>\|\s*/dev/(?!null\b|stdout\b|stderr\b)', "clobber redirect to a device file"),
    (r'\bgit\b[^;&|]{0,500}\b(?:checkout|switch)\b[^;&|]{0,500}'
     r'\s(?:-[a-zA-Z]*f[a-zA-Z]*|--force|--discard-changes)(?=\s|$)',
     "git checkout/switch -f discards uncommitted work"),
    (r'\bgit\b[^;&|]{0,500}\brebase\b[^;&|]{0,500}\s(?:-[a-zA-Z]*x[a-zA-Z]*|--exec)(?=[\s=]|$)',
     "git rebase -x runs commands"),
    (r'\bgit\b[^;&|]{0,500}\bsubmodule\b[^;&|]{0,500}\bforeach\b',
     "git submodule foreach runs commands"),
    (r'\bgit\b[^;&|]{0,500}\s--ext-diff\b', "git --ext-diff runs a program"),
    (r'(?i:\bgit\b[^;&|]{0,500}\s(?:-c|--config-env)[=\s]*["\']?' + _GIT_RISKY_KEY + ')',
     "git -c sets a code-running config key"),
    (r'(?i:\bgit\b[^;&|]{0,500}\sconfig\b(?![^;&|]{0,500}\s(?:--get(?:-all|-regexp|-urlmatch)?'
     r'|--list|-l|--unset(?:-all)?|--show-origin|--show-scope)(?=\s|$))'
     r'[^;&|]{0,500}\s["\']?' + _GIT_RISKY_KEY + ')',
     "git config sets a code-running key"),
]


# Shell builtins that smuggle a payload past base-command inspection. Checked in
# command position per segment, which still catches `exec rm -rf /` and
# `git status && eval x` without matching `exec` inside an argument list.
_SHELL_BUILTIN_DENY = {"eval", "exec"}

# `VAR=value cmd` is a standard shell prefix; without this the validator read
# `XDEBUG_MODE=coverage` as the base command and rejected it. This is an ALLOWLIST,
# not a denylist, and the polarity is the whole point: a denylist of dangerous
# names can never be complete, and the misses grant execution to commands this
# module allowlists (RUBYOPT+bundle, JAVA_TOOL_OPTIONS/GRADLE_OPTS/MAVEN_OPTS+
# gradlew/mvn, CLASSPATH+javac, GIT_CONFIG_COUNT/GIT_SSH_COMMAND+git,
# NODE_OPTIONS+node, GEM_HOME, PYTHONHOME, npm_config_*). Anything not listed is
# refused by name. LANG/LC_ALL/TZ grant no execution but do steer locale and
# output; they are kept because build gates legitimately set them. Extend this set
# only with an argument that the variable cannot influence which code runs.
_ENV_ASSIGN_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*=')
_SAFE_ENV_ASSIGN_NAMES = {
    "CI", "COVERAGE", "XDEBUG_MODE", "NODE_ENV", "RAILS_ENV", "RACK_ENV",
    "RUST_BACKTRACE", "TZ", "LANG", "LC_ALL", "NO_COLOR", "FORCE_COLOR",
}

# Token strings shlex emits for command separators (with punctuation_chars).
# NOTE: "\n" is unreachable AFTER the per-line split in validate() - shlex only
# ever emitted it for an escaped newline, and those lines are now split first. It
# stays so that _split_segments() remains correct if called directly.
# A segment that is ONLY assignments (`S=/tmp/x` on its own line or before `;`) runs no
# command, so safe mode allows it - except for names that steer which code a LATER command
# in the same shell resolves or loads. Measured on session 60554075: 4 of 24 hook denials
# were `S=`, `P=`, `F=` scratch variables refused as "environment override".
_EXEC_STEERING_ENV_NAMES = {
    "PATH", "IFS", "LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "DYLD_INSERT_LIBRARIES",
    "DYLD_LIBRARY_PATH", "DYLD_FRAMEWORK_PATH", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
    "NODE_OPTIONS", "NODE_PATH", "PERL5LIB", "PERL5OPT", "RUBYLIB", "RUBYOPT", "GEM_HOME",
    "GEM_PATH", "CLASSPATH", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "BASH_ENV", "ENV",
    "PROMPT_COMMAND", "SHELL", "GIT_SSH_COMMAND", "GIT_CONFIG_COUNT", "GIT_EXEC_PATH",
    "GIT_DIR", "CDPATH", "HOME", "TMPDIR", "SUDO_ASKPASS", "SSH_ASKPASS", "EDITOR",
    "VISUAL", "PAGER", "GIT_PAGER", "MANPAGER", "BROWSER", "LESSOPEN", "LESSCLOSE",
}
_SEPARATORS = {";", "&&", "||", "|", "&", "|&", "\n"}
# Redirect operators: skip the operator and its target token when segmenting.
_REDIRECTS = {">", ">>", "<", "<<", "<<<", "<>", ">&", "&>", "&>>"}
