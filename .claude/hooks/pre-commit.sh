#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The ops configs this hook validates are PROJECT state; `find .claude/plans/` relative to
# the cwd validated nothing at all from a subdirectory, and `find` on a missing path is a
# stderr line this hook discards.
CK_ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
set -e

# =============================================================================
# Pre-Commit Hook
# Validates operations configs and checks staged files for secrets.
# Optionally runs the project build command if source files changed.
# =============================================================================

HOOK_NAME="pre-commit"
LOG_FILE="$SCRIPT_DIR/hooks.log"
[ -f "$SCRIPT_DIR/lib.sh" ] && . "$SCRIPT_DIR/lib.sh"

log() {
    local level="$1"
    shift
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$HOOK_NAME] [$level] $*" >> "$LOG_FILE" 2>/dev/null
    if [ "$level" = "ERROR" ] || [ "$level" = "WARN" ]; then
        echo "[$HOOK_NAME] $*" >&2
    fi
}

get_project_config() {
    local key="$1"
    local config="$SCRIPT_DIR/config.json"
    # Refuse a symlinked config: `project.build_cmd` is executed as a shell
    # command below, so a swapped-in symlink would be arbitrary code execution
    # triggered by an ordinary `git commit`.
    if [ -L "$config" ]; then
        log "ERROR" "refusing to read config.json: it is a symlink"
        return 1
    fi
    if [ -f "$config" ] && command -v python3 &>/dev/null; then
        python3 -c "import json, sys; c=json.load(open(sys.argv[1])); print(c.get('project',{}).get(sys.argv[2],''))" "$config" "$key" 2>/dev/null
    fi
}

# Screen a configured command through the same CommandValidator that guards the
# Bash tool, so `project.build_cmd` can't smuggle `rm -rf /` (or a curl-to-shell)
# into every commit. Returns 0 = cleared to run, 1 = flagged, 127 = no validator.
validate_configured_cmd() {
    local cmd="$1" root
    root="$(cd "$SCRIPT_DIR/../.." 2>/dev/null && pwd)" || root="$PWD"
    if command -v claudekit >/dev/null 2>&1; then
        claudekit check-command "$cmd" 2>&1
        return $?
    elif [ -d "$root/src/claudekit" ]; then
        PYTHONPATH="$root/src${PYTHONPATH:+:$PYTHONPATH}" \
            python3 -m claudekit.security check-command "$cmd" 2>&1
        return $?
    elif python3 -c 'import claudekit.security' 2>/dev/null; then
        # pip-installed package without the console script on PATH
        python3 -m claudekit.security check-command "$cmd" 2>&1
        return $?
    fi
    return 127
}

# ---------------------------------------------------------------------------
# Step 2: Check staged files for secrets
# ---------------------------------------------------------------------------
check_secrets() {
    log "INFO" "Checking staged files for secrets..."
    local has_secrets=0

    # Get list of staged files
    local staged_files
    staged_files=$(git diff --cached --name-only --diff-filter=ACM 2>/dev/null)

    if [ -z "$staged_files" ]; then
        log "INFO" "No staged files to check"
        return 0
    fi

    # Patterns that indicate potential secrets.
    # Deliberately exclude bare `token\s*:` and `password\s*:` (TypeScript type annotations).
    # Require an actual value after the separator: a quote, digit, or env var reference.
    # Quote classes come from lib.sh (ERE_QUOTE_CLASS = ["'] , negation = [^"']).
    # The previous inline `["\x27]` was NOT decoded by grep -E, so single-quoted
    # secrets slipped through entirely.
    # Built WITHOUT a `'` inside a double-quoted ${:-} default: that form opens a
    # single-quote context, bash reports `bad substitution`, the two statements merge and
    # `nq` ends up EMPTY - which shipped `api_key\\s*[:=]\\s*["']{8}`, i.e. eight
    # consecutive QUOTES. All seven value-bearing patterns were dead (measured: 0 of 7
    # planted credentials detected) and `private_key` was left over-broad.
    # `if` rather than `[ -z ... ] && ...` because this file runs under `set -e`.
    # Correct standalone: pre-commit.sh does not source lib.sh, so these defaults are the
    # only values that ever apply here.
    local q="${ERE_QUOTE_CLASS:-}"
    if [ -z "$q" ]; then q='["'"'"']'; fi
    local nq="${ERE_NOT_QUOTE_CLASS:-}"
    if [ -z "$nq" ]; then nq='[^"'"'"']'; fi
    local patterns=(
        "api_key\\s*[:=]\\s*${q}${nq}{8}"
        "apikey\\s*[:=]\\s*${q}${nq}{8}"
        "api_secret\\s*[:=]\\s*${q}${nq}{8}"
        "password\\s*=\\s*${q}${nq}{4}"
        "passwd\\s*=\\s*${q}${nq}{4}"
        "secret_key\\s*[:=]\\s*${q}${nq}{8}"
        "access_token\\s*[:=]\\s*${q}${nq}{8}"
        "private_key\\s*[:=]\\s*${q}"
        # `[ ]` is an ERE matching exactly one space, so detection is byte-for-byte
        # identical - but this file's own text now reads PRIVATE[ ]KEY, which the
        # pattern does not match. Do NOT 'fix' self-matching by excluding this file
        # or a region of it: that creates a named hiding place for a real key.
        'BEGIN RSA PRIVATE[ ]KEY'
        'BEGIN OPENSSH PRIVATE[ ]KEY'
        'BEGIN EC PRIVATE[ ]KEY'
        'BEGIN DSA PRIVATE[ ]KEY'
        'BEGIN PGP PRIVATE[ ]KEY'
    )

    # The alternation, built once. Each element is already an ERE.
    local combined_pattern
    combined_pattern=$(printf '%s|' "${patterns[@]}")
    combined_pattern="${combined_pattern%|}"

    while IFS= read -r file; do
        # Skip binary files, lock files, and config templates
        if [[ "$file" =~ \.(lock|png|jpg|jpeg|gif|ico|woff|woff2|ttf|eot|pdf)$ ]]; then
            continue
        fi
        if [[ "$file" =~ (config\.json|config\.template|\.example)$ ]]; then
            continue
        fi

        # ONE pass per file, not one per (file x pattern). This was a `git show | grep`
        # per pattern inside a per-file loop -- 2 subprocesses x N files x M patterns on
        # the commit path, where a single alternation does the same work. The matched
        # pattern is still reported, because "a secret is in this file somewhere" is not
        # an actionable message: `grep -oiE` names which alternative fired.
        local content
        content=$(git show ":$file" 2>/dev/null) || continue
        # Combined pass FIRST as a filter; only a file that matched pays for the
        # per-pattern identification. `grep -oiE` was the obvious way to name the match
        # and it is the wrong one: `-o` prints the MATCHED TEXT, which for
        # `api_key\s*[:=]\s*["'][^"']{8}` is the first eight characters of the secret --
        # into the hook log and the transcript. The whole point of this check is to keep
        # secrets out of places they should not be.
        if printf '%s\n' "$content" | grep -qiE "$combined_pattern" 2>/dev/null; then
            local hits=""
            for pattern in "${patterns[@]}"; do
                if printf '%s\n' "$content" | grep -qiE "$pattern" 2>/dev/null; then
                    hits="$hits${hits:+, }$pattern"
                fi
            done
            log "WARN" "Potential secret found in $file (patterns: $hits)"
            echo "WARNING: Potential secret detected in $file (matches: $hits)"
            has_secrets=1
        fi
    done <<< "$staged_files"

    if [ $has_secrets -ne 0 ]; then
        echo ""
        echo "SECRETS CHECK FAILED"
        echo "Review the warnings above and remove the secrets from staged content."
        echo "Sanctioned ways forward: remove the value and commit a reference to a"
        echo "secret store; unstage the file; or, for a genuine false positive, narrow"
        echo "the pattern in .claude/hooks/pre-commit.sh (write literals as"
        echo "PRIVATE[ ]KEY so the definition cannot match itself). Do NOT skip files"
        echo "wholesale, and do NOT bypass with --no-verify (block-no-verify blocks it)."
        return 1
    fi

    log "INFO" "No secrets detected in staged files"
    return 0
}

# ---------------------------------------------------------------------------
# Step 3: Run build command if source files changed
# ---------------------------------------------------------------------------
run_build() {
    local build_cmd
    build_cmd=$(get_project_config "build_cmd" || echo "")

    if [ -z "$build_cmd" ]; then
        log "INFO" "No build_cmd configured, skipping build step"
        return 0
    fi

    # Check if any source files are staged (exclude docs, configs, etc.)
    local source_changed
    source_changed=$(git diff --cached --name-only --diff-filter=ACM 2>/dev/null | \
        grep -vE '\.(md|txt|json|yaml|yml|toml|cfg|ini|env|log)$' | \
        grep -vE '^(\.github|\.claude|docs|README|LICENSE|CHANGELOG)' | \
        head -1)

    if [ -z "$source_changed" ]; then
        log "INFO" "No source files changed, skipping build"
        return 0
    fi

    # Screen the configured command before handing it to a shell.
    local vout vrc
    vout="$(validate_configured_cmd "$build_cmd")"; vrc=$?
    if [ "$vrc" -eq 127 ]; then
        log "WARN" "CommandValidator unavailable — running build_cmd unscreened"
    elif [ "$vrc" -ne 0 ]; then
        log "ERROR" "Refusing to run build_cmd: ${vout:-policy violation}"
        echo "ERROR: config.json project.build_cmd was rejected by CommandValidator:"
        echo "  ${vout:-policy violation}"
        echo "Fix build_cmd in .claude/hooks/config.json — the hook will not execute it."
        return 1
    fi

    log "INFO" "Source files changed, running build: $build_cmd"
    echo "Running build: $build_cmd"

    if ! bash -c "$build_cmd" 2>&1; then
        log "ERROR" "Build failed"
        echo "ERROR: Build failed. Fix build errors before committing."
        return 1
    fi

    log "INFO" "Build succeeded"
    return 0
}

# Advisory only (never changes the exit code; no auto review per the Token Policy):
# WARN when the commit stages a non-doc file and the newest recorded plan review is
# missing or is not APPROVED with score >= 90.
check_review_record() {
    local staged verdict
    staged=$(git diff --cached --name-only 2>/dev/null | grep -vE '\.(md|txt|rst)$' || true)
    [ -z "$staged" ] && return 0
    command -v python3 &>/dev/null || return 0
    verdict=$(python3 -c "
import glob, json, os, sys
best = None
for f in glob.glob(os.path.join(sys.argv[1], '.claude', 'reports', 'reviews', '*.plan.json')):
    try:
        d = json.load(open(f))
    except Exception:
        continue
    if isinstance(d, dict) and (best is None or str(d.get('recorded_utc', '')) > str(best.get('recorded_utc', ''))):
        best = d
if best is None:
    print('no recorded plan review')
elif best.get('decision') != 'APPROVED' or not isinstance(best.get('score'), int) or best['score'] < 90:
    print('newest plan review is %s/%s' % (best.get('score'), best.get('decision')))
" "$CK_ROOT" 2>/dev/null || true)
    if [ -n "$verdict" ]; then
        log "WARN" "review-record: $verdict (need APPROVED >= 90 before committing code); advisory only"
    fi
    return 0
}

# Advisory only (never changes the exit code): WARN on a high-entropy value assigned to a
# secret-looking name in the ADDED lines. Root is CK_ROOT (the project being committed), not
# SCRIPT_DIR/../.. (where the hook is installed): .gitleaksignore, .entropy-allow and src/ are
# project files. Fail-open: no python3 or an old package without the subcommand prints nothing.
check_entropy_advisory() {
    local top out line diff
    command -v python3 &>/dev/null || return 0
    top="$(git rev-parse --show-toplevel 2>/dev/null)" || return 0
    diff=$(git -C "$top" diff --cached -U0 --no-color --diff-filter=ACM 2>/dev/null || true)
    [ -n "$diff" ] || return 0
    if [ -d "$CK_ROOT/src/claudekit" ]; then
        out=$(printf '%s\n' "$diff" |
            PYTHONPATH="$CK_ROOT/src${PYTHONPATH:+:$PYTHONPATH}" \
            python3 -m claudekit.security scan-entropy --root "$CK_ROOT" 2>/dev/null || true)
    elif python3 -c 'import claudekit.security' 2>/dev/null; then
        out=$(printf '%s\n' "$diff" |
            python3 -m claudekit.security scan-entropy --root "$CK_ROOT" 2>/dev/null || true)
    elif [ -f "$SCRIPT_DIR/vendor/claudekit_security/cli.py" ]; then
        out=$(printf '%s\n' "$diff" |
            PYTHONPATH="$SCRIPT_DIR/vendor${PYTHONPATH:+:$PYTHONPATH}" \
            python3 -m claudekit_security scan-entropy --root "$CK_ROOT" 2>/dev/null || true)
    else
        return 0
    fi
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        case "$line" in entropy-advisory:*) ;; *) continue ;; esac
        log "WARN" "$line (advisory only; add ck-allow-entropy to the line or the path to .entropy-allow if this is a false positive)"
    done <<< "$out"
    return 0
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
main() {
    log "INFO" "Starting pre-commit hook"

    local exit_code=0

    # Check for secrets
    if ! check_secrets; then
        exit_code=1
    fi

    # Advisory review-record check (warns only)
    check_review_record

    # Advisory entropy scan of added lines (warns only)
    check_entropy_advisory

    # Run build if source files changed
    if ! run_build; then
        exit_code=1
    fi

    if [ $exit_code -eq 0 ]; then
        log "INFO" "Pre-commit hook passed"
    else
        log "ERROR" "Pre-commit hook failed"
    fi

    return $exit_code
}

main "$@"
