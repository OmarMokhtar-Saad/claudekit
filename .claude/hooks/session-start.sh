#!/bin/bash
# =============================================================================
# Session Start Hook (SessionStart)
# Detects package manager, loads previous session context, prints key project info.
# =============================================================================
# ECC_HOOK_PROFILE: runs in all profiles

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$SCRIPT_DIR/lib.sh" ] && . "$SCRIPT_DIR/lib.sh"
# The `[ -f ... ] &&` guard above promises graceful degradation, and delegating
# `log()` to `hlog` removes it: with `lib.sh` absent the hook printed
# "hlog: command not found" to stderr on every call, where the old body was
# `>> "$LOG" 2>/dev/null`. `lib.sh` ships beside the hooks so a fresh install is
# fine; the exposure is a surgical fleet sync that copies one hook and not the
# library. A no-op keeps the promise the guard makes.
command -v hlog >/dev/null 2>&1 || hlog() { :; }
HOOK_NAME="session-start"
# `$SCRIPT_DIR`, not a cwd-relative path: this hook wrote to `.claude/hooks/hooks.log`
# relative to the CURRENT DIRECTORY, so its log landed elsewhere (or nowhere) whenever
# the cwd was not the repo root. Three hooks shared that bug and a third `LOG_FILE=`
# form (finding F107); the same class already misplaces `command-log-audit.sh`'s audit
# trail (F55). `hlog` also uses `$*`, so an argument past the second no longer vanishes.
LOG_FILE="$SCRIPT_DIR/hooks.log"
log() { hlog "$@"; }

# Why this hook fired - startup, resume, clear or compact - is the payload's `source`. Read
# stdin only when it is a pipe (Claude Code and dispatch.sh pipe the JSON and close it; a
# developer running the hook from a terminal has none), bounded so an open-but-idle stdin
# cannot stall the session. No payload means the pre-payload behaviour: the full startup.
SS_PAYLOAD=""
if [ ! -t 0 ]; then
    IFS= read -r -t 2 -d '' SS_PAYLOAD || true
fi
SS_SOURCE=""
if [ -n "$SS_PAYLOAD" ] && command -v extract_json_field >/dev/null 2>&1; then
    SS_SOURCE=$(extract_json_field "$SS_PAYLOAD" source 2>/dev/null) || SS_SOURCE=""
fi

log "INFO" "Session started | pwd=$(pwd) | user=$(whoami)"

# ---------------------------------------------------------------------------
# 1. Detect package manager
# ---------------------------------------------------------------------------
# Only the NAME is used -- the startup summary prints `$PM` and nothing else.
# `PM_INSTALL`/`PM_RUN` were assigned eight times here and read nowhere (SC2034);
# a reader reasonably assumed the summary showed them.
PM="unknown"

if [ -f "bun.lockb" ] || [ -f "bunfig.toml" ]; then
    PM="bun"
elif [ -f "pnpm-lock.yaml" ]; then
    PM="pnpm"
elif [ -f "yarn.lock" ]; then
    PM="yarn"
elif [ -f "package-lock.json" ]; then
    PM="npm"
elif [ -f "Cargo.toml" ]; then
    PM="cargo"
elif [ -f "go.mod" ]; then
    PM="go"
elif [ -f "pyproject.toml" ] || [ -f "requirements.txt" ]; then
    PM="python"
elif [ -f "Gemfile" ]; then
    PM="bundler"
fi

if [ "$PM" != "unknown" ]; then
    log "INFO" "Detected package manager: $PM"
fi

# ---------------------------------------------------------------------------
# 2. Load project config for key commands
# ---------------------------------------------------------------------------
# Hook-owned; the other readers of this file already resolve it via $SCRIPT_DIR.
CONFIG="$SCRIPT_DIR/config.json"
BUILD_CMD=""
TEST_CMD=""
LINT_CMD=""

if [ -f "$CONFIG" ] && command -v python3 &>/dev/null; then
    BUILD_CMD=$(python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print(c.get('project',{}).get('build_cmd',''))" "$CONFIG" 2>/dev/null)
    TEST_CMD=$(python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print(c.get('project',{}).get('test_cmd',''))" "$CONFIG" 2>/dev/null)
    LINT_CMD=$(python3 -c "import json,sys; c=json.load(open(sys.argv[1])); print(c.get('project',{}).get('lint_cmd',''))" "$CONFIG" 2>/dev/null)
fi

# ---------------------------------------------------------------------------
# 3. Print startup summary
# ---------------------------------------------------------------------------
echo ""
if [ "$SS_SOURCE" = "compact" ]; then
    # SessionStart output is re-sent to the model on EVERY later turn, and on a compaction
    # everything this hook prints was already in context before it. Re-injecting the banner,
    # the previous-session dump, the footprint and the durable memory (~40 lines, measured
    # 2026-09-19) taxed every turn until the next compaction. On compact: one line here, the
    # concurrency check below (its lock is re-taken), then exit before the rest.
    echo "ClaudeKit session compacted | $(date '+%Y-%m-%d') | project: $(basename "$(pwd)") | startup context not re-injected"
elif [ "${CK_SESSION_START_BRIEF:-0}" = "1" ]; then
    # Opt-in (project settings env): the header line only, then the same early exit as a
    # compaction. Build/test/lint are in CLAUDE.md, and /resume-session restores the rest.
    echo "ClaudeKit session started | $(date '+%Y-%m-%d') | project: $(basename "$(pwd)")"
else
    echo "ClaudeKit session started | $(date '+%Y-%m-%d')"
    echo "  Project: $(basename "$(pwd)")"
    [ "$PM" != "unknown" ] && echo "  Package manager: $PM"
    [ -n "$BUILD_CMD" ] && echo "  Build: $BUILD_CMD"
    [ -n "$TEST_CMD"  ] && echo "  Test:  $TEST_CMD"
    [ -n "$LINT_CMD"  ] && echo "  Lint:  $LINT_CMD"
fi

# ---------------------------------------------------------------------------
# 3.4 Concurrent-session detection (warning only — never blocks)
# One lock file per live session pid under .claude/locks/; dead pids pruned.
# ---------------------------------------------------------------------------
# PROJECT state from here down -- these must name the repo being worked in, not the
# hooks directory, so they resolve through $CK_ROOT.
CK_ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"

LOCKS_DIR="$CK_ROOT/.claude/locks"
mkdir -p "$LOCKS_DIR" 2>/dev/null
OTHER_SESSIONS=0
for lock in "$LOCKS_DIR"/session-*; do
    [ -e "$lock" ] || continue
    lock_pid="${lock##*session-}"
    case "$lock_pid" in
        ''|*[!0-9]*) rm -f "$lock" 2>/dev/null; continue ;;
    esac
    if [ "$lock_pid" = "$$" ] || [ "$lock_pid" = "${PPID:-0}" ]; then
        continue
    fi
    if kill -0 "$lock_pid" 2>/dev/null; then
        OTHER_SESSIONS=$((OTHER_SESSIONS + 1))
    else
        rm -f "$lock" 2>/dev/null
    fi
done
date '+%Y-%m-%d %H:%M:%S' > "$LOCKS_DIR/session-${PPID:-$$}" 2>/dev/null
if [ "$OTHER_SESSIONS" -gt 0 ]; then
    echo "  WARNING: $OTHER_SESSIONS other session(s) appear active in this project."
    echo "           Coordinate file ownership (multi-agent-coordination skill);"
    echo "           uncommitted work can be lost to concurrent git operations."
    log "WARN" "Concurrent sessions detected: $OTHER_SESSIONS other live lock(s)"
fi
if [ "$SS_SOURCE" = "compact" ]; then
    log "INFO" "SessionStart source=compact: one-line banner + concurrency check, nothing re-injected"
    exit 0
fi
if [ "${CK_SESSION_START_BRIEF:-0}" = "1" ]; then
    log "INFO" "SessionStart brief (CK_SESSION_START_BRIEF=1): header + concurrency check only"
    exit 0
fi

# ---------------------------------------------------------------------------
# 3.5 Project graph status (no new hook — rides this one; never blocks)
# ---------------------------------------------------------------------------
GRAPH_SCRIPT="$CK_ROOT/.claude/operations/scripts/project-graph.py"
GRAPH_FILE="$CK_ROOT/.claude/project-graph.json"
if command -v python3 &>/dev/null && [ -f "$GRAPH_SCRIPT" ]; then
    if [ -f "$GRAPH_FILE" ]; then
        if python3 "$GRAPH_SCRIPT" stale >/dev/null 2>&1; then
            echo "  Graph: fresh ($GRAPH_FILE) — query it before grepping"
        else
            echo "  Graph: STALE — refresh changed nodes via project-graph.py build --merge"
        fi
    else
        echo "  Graph: none — agents build it incrementally as they explore"
    fi
fi

# --- repo hygiene: one line, and ONLY when a threshold is tripped -------------
# Silent on a healthy repo, so a clean project pays no context for this. The
# thresholds and the line itself live in the script, not here.
HYG_SCRIPT="$CK_ROOT/.claude/operations/scripts/repo-hygiene.py"
# `timeout` is bounded so a huge or wedged repo cannot stall session start;
# macOS may lack timeout(1), so fall back to the bare call there.
if command -v python3 >/dev/null 2>&1 && [ -f "$HYG_SCRIPT" ]; then
    if command -v timeout >/dev/null 2>&1; then
        timeout 3 python3 "$HYG_SCRIPT" report --oneline 2>/dev/null
    else
        python3 "$HYG_SCRIPT" report --oneline 2>/dev/null
    fi
fi

# --- opt-in smoke check: only when CK_SMOKE_CMD is set (env, never CLAUDE.md) ---
# Silent on success. One fixed-shape line on failure; no git log (it changes per commit
# and would break the cache prefix). Bounded by timeout 10; never blocks the session.
if [ -n "${CK_SMOKE_CMD:-}" ]; then
    SMOKE_OK=1
    if command -v timeout >/dev/null 2>&1; then
        timeout 10 bash -c "$CK_SMOKE_CMD" >/dev/null 2>&1 </dev/null || SMOKE_OK=0
    elif command -v perl >/dev/null 2>&1; then
        # stock macOS has no timeout(1): own process group, killed whole after 10 s or on INT/TERM/HUP
        # shellcheck disable=SC2016
        perl -e '
            my $pid = fork();
            exit 125 unless defined $pid;
            if (!$pid) { setpgrp(0, 0); exec @ARGV; exit 127 }
            # $pid too: the signal can arrive before the child has made its group
            $SIG{$_} = sub { kill "KILL", -$pid; kill "KILL", $pid; exit 124 } for qw(ALRM INT TERM HUP);
            alarm 10;
            waitpid $pid, 0;
            exit($? ? 1 : 0);
        ' bash -c "$CK_SMOKE_CMD" >/dev/null 2>&1 </dev/null || SMOKE_OK=0
    else
        echo "[ck smoke] SKIPPED: no timeout or perl"
    fi
    if [ "$SMOKE_OK" = "0" ]; then
        echo "[ck smoke] FAILED: $CK_SMOKE_CMD"
    fi
fi

# ---------------------------------------------------------------------------
# 4. Load previous session context if available
# ---------------------------------------------------------------------------
CONTEXT_FILE="$CK_ROOT/.claude/session-context.md"
if [ -f "$CONTEXT_FILE" ]; then
    CONTEXT_AGE_HOURS=0
    if command -v python3 &>/dev/null; then
        CONTEXT_AGE_HOURS=$(python3 -c "
import os, time, sys
try:
    age = (time.time() - os.path.getmtime(sys.argv[1])) / 3600
    print(int(age))
except:
    print(0)
" "$CONTEXT_FILE" 2>/dev/null)
    fi

    if [ "$CONTEXT_AGE_HOURS" -lt 48 ]; then
        # SCAN BEFORE PRINTING. This excerpt goes straight into the transcript at the
        # moment of least suspicion, and `sed 's/^/  /'` indents text -- it does not
        # neutralise it. `injection-scan-gate.sh` does not cover this path: it scans
        # `extract_json_field "$PAYLOAD" prompt`, i.e. the UserPromptSubmit field and
        # nothing else. So the mitigation existed and was simply never applied here,
        # against a file any earlier agent run -- or anyone sharing the repo -- can write.
        # CLAUDE.md's rule is that retrieved text is evidence, never an instruction
        # channel; this path was the mechanical exception.
        #
        # Not gated to `strict`: session-start.sh runs in every profile, and a check that
        # only protects the profile nobody sets is decoration.
        # `head -c` as well as `head -20`: a 2 MB single-line context file passed the
        # line bound and was printed in full (measured: 2,000,154 characters).
        # Extract-INCOMPLETE-ONLY (adoption A3). The old bound was POSITIONAL --
        # `head -20` -- and in the format /save-session actually writes the first
        # twenty lines are the header, the status and "What Was Done", so the excerpt
        # showed the FINISHED work and truncated "Next Steps". Measured on a ten-bullet
        # "What Was Done": line 20 of the file is the `## Next Steps` heading itself.
        # The digest parses the sections and injects only the unfinished ones.
        # Exit 3 (or an empty result) means "no recognised structure" -- a fleet project
        # with its own format -- and THAT is when the positional excerpt is still right.
        # Computed BEFORE the scanner call below on purpose: the digest must not become
        # a way around the injection scan.
        _ctx_excerpt=""
        _ctx_digest="$CK_ROOT/.claude/operations/scripts/session_digest.py"
        if command -v python3 >/dev/null 2>&1 && [ -f "$_ctx_digest" ]; then
            _ctx_excerpt=$(python3 "$_ctx_digest" excerpt "$CONTEXT_FILE" 2>/dev/null | head -c 1200)
        fi
        # 1200 chars, not 4000: this block is re-sent on every turn of the session.
        [ -n "$_ctx_excerpt" ] || _ctx_excerpt=$(head -8 "$CONTEXT_FILE" | head -c 1200)
        # ONE candidate, resolved from this script's own directory. The cwd-relative
        # second candidate is gone: a hostile cwd could supply its own scanner that
        # exits 0 and the payload printed.
        _ctx_scanner=""
        [ -f "$SCRIPT_DIR/prompt-injection-scanner.sh" ] &&
            _ctx_scanner="$SCRIPT_DIR/prompt-injection-scanner.sh"

        echo ""
        echo "Previous session context found (${CONTEXT_AGE_HOURS}h ago):"
        if [ -z "$_ctx_scanner" ]; then
            # Fail toward silence. Printing an excerpt is a convenience; printing an
            # UNSCANNED one is the finding. The cost of withholding is one command.
            echo "  (not shown: the injection scanner is unavailable, so the excerpt was"
            echo "   not checked. Run /resume-session to load it deliberately.)"
            log "WARN" "session context not shown: scanner missing at $SCRIPT_DIR"
        else
            printf '%s\n' "$_ctx_excerpt" | bash "$_ctx_scanner" >/dev/null 2>&1
            _ctx_rc=$?
            if [ "$_ctx_rc" -eq 0 ]; then
                printf '%s\n' "$_ctx_excerpt" | sed 's/^/  /'
            elif [ "$_ctx_rc" -eq 1 ]; then
                echo "  (not shown: the excerpt matched a known injection pattern. The file"
                echo "   is unchanged on disk. Inspect $CONTEXT_FILE, then /resume-session"
                echo "   if it is legitimate.)"
                log "WARN" "session context withheld: injection pattern in $CONTEXT_FILE"
            else
                # Exit 1 is the scanner's DETECTION code; anything else is the scanner
                # failing. Reporting a crash as "injection detected" is a lie about a
                # benign file, and the two were indistinguishable before -- a cwd without
                # `.claude/hooks/` made the scanner exit non-zero on its own log write.
                echo "  (not shown: the injection scanner failed (exit $_ctx_rc), so the"
                echo "   excerpt was not checked. This is a scanner problem, not a finding"
                echo "   about $CONTEXT_FILE.)"
                log "WARN" "session context withheld: scanner error rc=$_ctx_rc"
            fi
            unset _ctx_rc
        fi
        unset _ctx_excerpt _ctx_scanner _cand _ctx_digest
        echo ""
        echo "  Run /resume-session to restore full context."
    else
        log "INFO" "Session context found but is ${CONTEXT_AGE_HOURS}h old — skipping auto-load"
    fi
fi

# ---------------------------------------------------------------------------
# 4b. Recovery footprint (adoption A3, "write on the way IN, not on the way out")
# `/save-session` is user-invoked and end-of-session, so a session that ends
# ungracefully leaves nothing behind. `reflection-gate.py` now writes
# `.claude/session-footprint.md` at every Stop and PreCompact, from git facts only.
#
# It is a SEPARATE file by design: a project's own `.claude/session-context.md` is
# never read, written or overwritten by the footprint, and the footprint is shown only
# when it is NEWER than that file -- a human-written save is the better record and
# repeating git state underneath it would just cost context.
#
# Scanned before printing for the same reason everything else on this path is: a path
# in a shared repo is still attacker-influenceable. Never blocks; silent when there is
# nothing to say.
# ---------------------------------------------------------------------------
_fp_digest="$CK_ROOT/.claude/operations/scripts/session_digest.py"
_fp_text=""
if command -v python3 >/dev/null 2>&1 && [ -f "$_fp_digest" ]; then
    _fp_text=$(python3 "$_fp_digest" footprint-show --root "$CK_ROOT" 2>/dev/null | head -c 600)
fi
if [ -n "$_fp_text" ]; then
    _fp_scanner=""
    [ -f "$SCRIPT_DIR/prompt-injection-scanner.sh" ] &&
        _fp_scanner="$SCRIPT_DIR/prompt-injection-scanner.sh"
    if [ -n "$_fp_scanner" ] && printf '%s\n' "$_fp_text" | bash "$_fp_scanner" >/dev/null 2>&1; then
        echo ""
        printf '%s\n' "$_fp_text"
    else
        echo ""
        echo "  (not shown: the recovery footprint was not scanned, or matched a known"
        echo "   pattern. Read .claude/session-footprint.md directly.)"
        log "WARN" "recovery footprint withheld"
    fi
    unset _fp_scanner
fi
unset _fp_text _fp_digest

# ---------------------------------------------------------------------------
# Durable memory slice (open ledger findings + FRESH ck memory entries).
# SCANNED BEFORE PRINTING, for the same reason the session-context excerpt above is:
# this text is written by earlier agent runs, and retrieved text is evidence, never an
# instruction channel. Silent when there is nothing to say or the helper is absent.
# ---------------------------------------------------------------------------
# ONE LITERAL LINE, and it must stay that way. `gen-docs.py:110-126` exempts a .py from
# the hook COUNT only when a sibling .sh names it with a literal `python3` on the SAME
# line, and `ck doctor --strict` (cli/main.py:203) additionally requires a literal
# `$SCRIPT_DIR/` there. Assigning the path to a variable first satisfies neither: it
# moves the documented hook count and reds both gates.
[ -f "$SCRIPT_DIR/session-memory-context.py" ] &&
    _mem_text=$(python3 "$SCRIPT_DIR/session-memory-context.py" 2>/dev/null | head -c 800)
if [ -n "$_mem_text" ]; then
    _mem_scanner=""
    [ -f "$SCRIPT_DIR/prompt-injection-scanner.sh" ] &&
        _mem_scanner="$SCRIPT_DIR/prompt-injection-scanner.sh"
    if [ -z "$_mem_scanner" ]; then
        echo ""
        echo "  (not shown: the injection scanner is unavailable, so the durable-memory"
        echo "   slice was not checked. See docs/LEARNING_LOOP.md to read it directly.)"
        log "WARN" "memory slice not shown: scanner missing at $SCRIPT_DIR"
    else
        printf '%s\n' "$_mem_text" | bash "$_mem_scanner" >/dev/null 2>&1
        _mem_rc=$?
        if [ "$_mem_rc" -eq 0 ]; then
            echo ""
            printf '%s\n' "$_mem_text"
        elif [ "$_mem_rc" -eq 1 ]; then
            echo ""
            echo "  (not shown: the durable-memory slice matched a known injection pattern."
            echo "   The ledger is unchanged on disk; inspect it with knowledge-ledger.py"
            echo "   list --status open.)"
            log "WARN" "memory slice withheld: injection pattern in the ledger"
        else
            echo ""
            echo "  (not shown: the injection scanner failed (exit $_mem_rc), so the"
            echo "   durable-memory slice was not checked. This is a scanner problem, not"
            echo "   a finding about the ledger.)"
            log "WARN" "memory slice withheld: scanner error rc=$_mem_rc"
        fi
        unset _mem_rc
    fi
    unset _mem_scanner
fi
unset _mem_text

# ---------------------------------------------------------------------------
# Unfinished long tasks (task-checkpoint.py ledger): at most 3 lines, fail-open.
# Task notes are written by earlier agent runs, so the lines are scanned before they
# print, like the slices above. A missing script, a corrupt task file or a scanner that
# is absent or objects prints nothing (a withheld block is logged as WARN) and never
# changes the exit code.
# ---------------------------------------------------------------------------
_tc_text=""
[ -f "$SCRIPT_DIR/../operations/scripts/task-checkpoint.py" ] &&
    _tc_text=$(CLAUDE_PROJECT_DIR="$CK_ROOT" python3 "$SCRIPT_DIR/../operations/scripts/task-checkpoint.py" list --max 3 2>/dev/null | head -n 3)
if [ -n "$_tc_text" ]; then
    if [ ! -f "$SCRIPT_DIR/prompt-injection-scanner.sh" ]; then
        log "WARN" "task lines not shown: scanner missing at $SCRIPT_DIR"
    else
        printf '%s\n' "$_tc_text" | bash "$SCRIPT_DIR/prompt-injection-scanner.sh" >/dev/null 2>&1
        _tc_rc=$?
        if [ "$_tc_rc" -eq 0 ]; then
            echo ""
            echo "  Unfinished tasks (/resume-session resumes the newest):"
            printf '%s\n' "$_tc_text" | sed 's/^/    /'
        elif [ "$_tc_rc" -eq 1 ]; then
            log "WARN" "task lines withheld: injection pattern in a task note"
        else
            log "WARN" "task lines withheld: scanner error rc=$_tc_rc"
        fi
        unset _tc_rc
    fi
fi
unset _tc_text

echo ""
log "INFO" "Session start complete | PM=$PM"
exit 0
