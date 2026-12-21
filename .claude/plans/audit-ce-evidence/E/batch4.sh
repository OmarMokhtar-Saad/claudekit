#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E
M=$R/mut4.sh
export TAILN=4
$M M112a .claude/hooks/command-guard.sh '[ "$RC" -ne 0 ] && [ "$RC" -ne 2 ] && [ "$RC" -ne 127 ]' '[ "$RC" -ne 0 ] && [ "$RC" -ne 127 ]' 0 -- tests/test_command_guard_crash.py
$M M116a src/claudekit/cli/main.py 'text = args.text or args.id or ""' 'text = args.text or ""' 0 -- tests/test_decisions.py
$M M116b .claude/hooks/session-start.sh 'if command -v python3 >/dev/null 2>&1 && [ -f "$HYG_SCRIPT" ]; then' 'if command -v python3 >/dev/null 2>&1 && [ -f "$HYG_SCRIPT" ] && [ -f "$GRAPH_FILE" ]; then' 0 -- tests/test_session_start_hygiene.py
$M M116c .claude/hooks/session-start.sh 'if command -v python3 >/dev/null 2>&1 && [ -f "$HYG_SCRIPT" ]; then' 'if command -v python3 >/dev/null 2>&1 && [ -f "$HYG_SCRIPT" ] && [ ! -f "$GRAPH_FILE" ]; then' 0 -- tests/test_session_start_hygiene.py
$M M122a .claude/hooks/session-model.py 'args = _args_from_proc(pid) or _args_from_ps(pid)' 'args = _args_from_ps(pid) or _args_from_proc(pid)' 0 -- tests/test_session_model_argv.py
$M M129a tests/test_concurrency_guard.py '        os.environ.update(env)
' '        pass
' 0 -- tests/test_concurrency_guard.py -k "minimal or strict or unset or hatch"
$M M161a tests/test_command_guard_crash.py 'dst = hooks / f"_mutant_{tag}_command-guard.sh"' 'dst = HOOKS / f"_mutant_{tag}_command-guard.sh"' 0 -- tests/test_command_guard_crash.py
rm -f $R/r4/.claude/hooks/_mutant_*
cd $R/r4; git status --short | head -3; echo BATCH-DONE
