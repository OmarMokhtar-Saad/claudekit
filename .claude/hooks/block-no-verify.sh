#!/usr/bin/env bash
# =============================================================================
# Block --no-verify Hook (PreToolUse — Bash, Write, Edit)
# Prevents bypassing git hooks via the --no-verify flag.
# Also denies review-record.py --owner-approved to agents, under EVERY profile
# (see "Agent self-approval" below).
# Blocks with exit 2 + stderr (the only contract Claude Code honors).
# =============================================================================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK_NAME="block-no-verify"
LOG_FILE="$SCRIPT_DIR/hooks.log"
[ -f "$SCRIPT_DIR/lib.sh" ] && . "$SCRIPT_DIR/lib.sh"

TOOL_INPUT=$(cat)

# --- Agent self-approval: review-record.py --owner-approved -------------------
# Checked BEFORE the profile guard below, so it binds under every profile. The
# approval gate this flag bypasses (plan-gate.sh -> review-record.py
# plan-check) is profile-independent, so the guard on its escape hatch is too; this
# repo runs its own sessions on the lightest profile, where a guard that stood
# down would never bind.
#
# --owner-approved records an APPROVED verdict with no parsed review. It is for
# the human owner, typed in their own terminal or a `!` shell command, neither
# of which passes through PreToolUse. From an agent it is self-approval.
#
# The match is broad on purpose: quote and backslash characters are deleted
# first; the WHOLE command is scanned, not one ;&| segment, so `bash -c`, a
# heredoc or a variable set earlier on the line is still seen; the full flag
# counts anywhere (a renamed copy of the script), and any argparse prefix of it
# (--ow, --owne, ...) counts on a command that names review-record. An
# unparseable payload is scanned raw: fail closed.
# SPEED BUMP AGAINST AGENTS, NOT A SANDBOX: a script file written first, a
# python -c call to write_verdict(), or a hand-written record file get past it.
OWNER_FLAG="--owner-approved"
OWNER_SCAN=$(extract_json_field "$TOOL_INPUT" command) || OWNER_SCAN="$TOOL_INPUT"
OWNER_SCAN=$(printf '%s' "$OWNER_SCAN" | tr -d "\"'\\\\")
OWNER_HIT=""
for OWNER_TOK in $(printf '%s' "$OWNER_SCAN" | grep -oE -e '--ow[a-z-]*'); do
    if [ "$OWNER_TOK" = "$OWNER_FLAG" ]; then
        OWNER_HIT=1
    fi
    case "$OWNER_FLAG" in
        "$OWNER_TOK"*)
            if printf '%s' "$OWNER_SCAN" | grep -q 'review-record'; then
                OWNER_HIT=1
            fi
            ;;
    esac
done
if [ -n "$OWNER_HIT" ]; then
    deny "BLOCKED: an agent may not record an approval without a review.

Only a reviewer's report authorises execution. Spawn a fresh code-reviewer
(reviewer, for a plan), save its full output to a file, and bind it:
  python3 .claude/operations/scripts/review-record.py write <plan> <ops> --from-review <file>
Do not ask the user to type a score or run an approval for you.
(Searching source for the flag? Leave off its two leading dashes.)"
fi

# --- Queue receipts / inbox paths: ck receipt / ck ship only -------------------
# Checked BEFORE the profile guard below, for the same reason as the owner-approved
# check above: it binds under every profile. Runs for Write/Edit tools too (the
# registry matcher lists them). Write/Edit: only PATH fields are scanned (never
# content), so a doc that merely mentions the path is fine. Bash: the whole command
# is scanned. One python3 call prints every path field and the command; if it fails
# the raw payload is scanned instead (fail closed). Quote and backslash characters
# are deleted first. SPEED BUMP AGAINST AGENTS, NOT A SANDBOX: `..` segments, a
# script file or a symlink get past it; the dispatcher re-checks the receipt sha.
# >>> queue-path-block
QP_SCAN=$(printf '%s' "$TOOL_INPUT" | python3 -c '
import json,sys; d=json.load(sys.stdin); out=[]
for sc in (d, d.get("tool_input") or {}, d.get("input") or {}):
    if isinstance(sc, dict): out += [str(sc[k]) for k in ("file_path","path","target_file","notebook_path","command") if sc.get(k)]
print("\n".join(out))
' 2>/dev/null) || QP_SCAN="$TOOL_INPUT"
QP_SCAN=$(printf '%s' "$QP_SCAN" | tr -d "\"'\\\\")
case "$QP_SCAN" in
    *claudekit/receipts|*claudekit/receipts/*|*/Shared/*/inbox|*/Shared/*/inbox/*|*.claude/queue/inbox|*.claude/queue/inbox/*)
        deny "BLOCKED: this touches a queue receipts or inbox path.

Receipts and the queue inbox are written only by the tools that own them:
use ck receipt / ck ship (read a receipt with: ck receipt --check).
(A script, a symlink or a '..' path is not a way around this: the dispatcher
re-checks the receipt sha.)"
        ;;
    *"ck queue grant"*|*"claudekit queue grant"*)
        deny "BLOCKED: grants come only from the owner's typed /queue prompt.

The grant receiver is run by the queue-events hook and the owner's own
terminal, never by an agent tool call. (Same speed bump as the path block
above, not a sandbox.)"
        ;;
esac
# The quarantine list and its journal, by bare name, on a lower-cased copy
# (macOS file names are case-insensitive). A copy whose target does not name the
# file gets past; the journal digest on the next tick is the detective control.
case "$(printf '%s' "$QP_SCAN" | tr '[:upper:]' '[:lower:]')" in
    *quarantine.json*|*quarantine.log*)
        deny "BLOCKED: only the owner edits the quarantine list; read it with ck queue quarantine.

(Same speed bump as the path block above, not a sandbox.)"
        ;;
esac
# <<< queue-path-block

[ "${ECC_HOOK_PROFILE:-standard}" = "minimal" ] && exit 0

# Fail closed: an unparseable payload to a blocking guard is blocked, not allowed.
CMD=$(extract_json_field "$TOOL_INPUT" command) || deny \
    "BLOCKED: could not parse the tool payload; refusing to run an unverified command."

# Nothing to check if there is no command.
[ -z "$CMD" ] && exit 0

# Strip quoted substrings so a commit *message* that merely mentions the flag
# (e.g. git commit -m "wip --no-verify") is not mistaken for an actual bypass.
CMD_NOQUOTES=$(printf '%s' "$CMD" | sed "s/'[^']*'//g; s/\"[^\"]*\"//g")

# Block only when --no-verify appears as a flag inside a real git invocation.
if printf '%s' "$CMD_NOQUOTES" | grep -qE '(^|[;&|]|[[:space:]])git[[:space:]][^;&|]*--no-verify'; then
    deny "BLOCKED: The --no-verify flag bypasses git hooks and is not allowed.

Blocked command: $CMD

Why: --no-verify skips pre-commit and commit-msg hooks, which enforce code
quality, prevent secrets from being committed, and validate commit messages.

Alternatives:
  1. Fix the issue the hook is catching.
  2. If the hook is wrong, fix the hook.
  3. If a bypass is genuinely required, ask the user explicitly."
fi

# Force-push policy (bash 3.2 safe). Per command segment: a forced `git push`
# (--force, short cluster with f, or +refspec; --force-with-lease and
# --force-if-includes do not count) aimed at a protected target (main, master,
# HEAD, --all/--mirror, or no explicit refspec) is denied; any other forced push
# only warns. Quoted text was already stripped into CMD_NOQUOTES.
PUSH_RE='^[[:space:]]*git([[:space:]]+(-C[[:space:]]+[^[:space:]]+|-c[[:space:]]+[^[:space:]]+|--[a-z-]+(=[^[:space:]]+)?))*[[:space:]]+push([[:space:]]|$)'
FORCED_ANY=0
PROTECTED_HIT=0
# shellcheck disable=SC2020
SEGMENTS=$(printf '%s' "$CMD_NOQUOTES" | tr ';&|' '\n\n\n')
OLD_IFS=$IFS
IFS='
'
set -f
for seg in $SEGMENTS; do
    [[ $seg =~ $PUSH_RE ]] || continue
    IFS=$OLD_IFS
    # shellcheck disable=SC2086
    set -- $seg
    seen_push=0
    forced=0
    protected=0
    npos=0
    skip_next=0
    for tok in "$@"; do
        if [ "$seen_push" = 0 ]; then
            if [ "$skip_next" = 1 ]; then skip_next=0; continue; fi
            case "$tok" in
                -C|-c) skip_next=1 ;;
                push) seen_push=1 ;;
            esac
            continue
        fi
        if [ "$skip_next" = 1 ]; then skip_next=0; continue; fi
        case "$tok" in
            --force-with-lease*|--force-if-includes) ;;
            --force) forced=1 ;;
            --all|--mirror) protected=1 ;;
            --repo|-o|--push-option|--receive-pack|--exec) skip_next=1 ;;
            --*) ;;
            -*f*) forced=1 ;;
            -*) ;;
            *)
                npos=$((npos + 1))
                case "$tok" in +*) forced=1 ;; esac
                if [ "$npos" -ge 2 ]; then
                    ref=${tok#+}
                    ref=${ref##*:}
                    ref=${ref#refs/heads/}
                    case "$ref" in main|master|HEAD) protected=1 ;; esac
                fi
                ;;
        esac
    done
    [ "$npos" -lt 2 ] && protected=1
    if [ "$forced" = 1 ]; then
        FORCED_ANY=1
        [ "$protected" = 1 ] && PROTECTED_HIT=1
    fi
    IFS='
'
done
set +f
IFS=$OLD_IFS

if [ "$PROTECTED_HIT" = 1 ]; then
    deny "BLOCKED: forced git push to a protected target (main, master, HEAD, --all/--mirror, or no explicit refspec).

Blocked command: $CMD

Why: a force push rewrites shared history and cannot be undone from here.

Alternatives:
  1. Use --force-with-lease on a feature branch.
  2. Push a new commit instead of rewriting history.
  3. If a forced push is genuinely required, ask the user explicitly."
fi

if [ "$FORCED_ANY" = 1 ]; then
    hlog "WARN" "forced git push to a non-protected ref: $CMD"
    echo "WARNING: git push --force can overwrite remote history. Prefer --force-with-lease."
fi

exit 0
