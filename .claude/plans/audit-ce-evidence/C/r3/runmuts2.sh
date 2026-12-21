#!/bin/bash
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/r3
O=.claude/operations/scripts
HR="tests/test_handoff_receipt.py"
IC="tests/test_instruction_conflicts.py"
FS="tests/test_fleet_sync_atomic.py tests/test_fleet_sync_autocompact.py tests/test_fleet_sync_errors.py tests/test_fleet_skill_phase_a.py"
SS="tests/test_session_start_resume.py"
CL="tests/test_changelog_check.py tests/test_changelog_release.py"
./mut3.sh H1-hr-version-newer src/claudekit/handoff_receipt.py 's/if version > SCHEMA_VERSION:/if version > SCHEMA_VERSION + 1:/' $HR
./mut3.sh H2-hr-max-items src/claudekit/handoff_receipt.py 's/if len(items) > _MAX_ITEMS:/if len(items) > _MAX_ITEMS + 1:/' $HR
./mut3.sh H3-hr-pending-cap src/claudekit/handoff_receipt.py 's/"pending": pending\[:_MAX_ITEMS\]/"pending": pending[:_MAX_ITEMS + 1]/' $HR
./mut3.sh H4-hr-rename-arrow src/claudekit/handoff_receipt.py 's/split(" -> ")\[-1\]/split(" -> ")[0]/' $HR
./mut3.sh H5-hr-invalid-writes src/claudekit/handoff_receipt.py '/^def write/,/^def read/s/    if errors:/    if False:/' $HR
./mut3.sh IC1-fence src/claudekit/instruction_conflicts.py 's/if in_fence or _PROHIBITION.search(line):/if _PROHIBITION.search(line):/' $IC
./mut3.sh IC2-allow-text src/claudekit/instruction_conflicts.py 's/a\["text"\] in hit.excerpt/True/' $IC
./mut3.sh IC3-allow-path src/claudekit/instruction_conflicts.py 's/a\["path"\] == hit.path and //' $IC
./mut3.sh FS1-count-ambig $O/fleet_sync_carry.py 's/if count != 1:/if False:/' $FS
./mut3.sh FS2-already-current $O/fleet_sync_carry.py 's/addition = "" if "verification-gap-lens" in body else GAP_LENS_LINES/addition = GAP_LENS_LINES/' $FS
./mut3.sh FS3-bool-window $O/fleet_sync_carry.py 's/if isinstance(value, bool) or not isinstance(value, int):/if not isinstance(value, int):/' $FS
./mut3.sh FS4-crlf $O/fleet_sync_carry.py 's/if "\\r\\n" in body:/if False:/' $FS
./mut3.sh SS1-head3 .claude/hooks/session-start.sh 's/head -n 3)/head -n 30)/' $SS
./mut3.sh SS2-scanner-gate .claude/hooks/session-start.sh 's#_tc_text" | bash "$SCRIPT_DIR/prompt-injection-scanner.sh" >/dev/null 2>&1; then#_tc_text" | cat >/dev/null; then#' $SS
./mut3.sh CL1-nameRE scripts/build-changelog.py 's/\[a-z0-9\]\[a-z0-9-\]\*\\.md/.*/' $CL
