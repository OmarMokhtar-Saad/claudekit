#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
T=$R/r3/fresh; M=$R/r5/mut5.sh; O=.claude/operations/scripts
cd $T
ls_(){ grep -rlE "$1" tests --include=*.py | sort | tr '\n' ' '; }
ATOM=$(ls_ 'atomic_io|task-checkpoint|task_checkpoint|fleet.sync|fleet_sync')
TC=$(ls_ 'task-checkpoint|task_checkpoint|tasks/|reflection_ledger|session.start')
FC=$(ls_ 'failure-classify|failure_classify|failure.classif')
HR=$(ls_ 'handoff|save-session|resume-session')
FS=$(ls_ 'fleet.sync|fleet_sync|fleet_sync_carry|verification-gap|gap-lens|GAP_LENS|fleet_skill')
SS=$(ls_ 'session.start|session_start')
echo "clean_before=$(git -C $T status --short | wc -l | tr -d ' ')"
bash $M M2-secret-mode $O/atomic_io.py 's/(0o600 if secret else 0o644)/(0o644 if secret else 0o644)/' $ATOM
bash $M M16-tc-symlink $O/task-checkpoint.py 's/if not os.path.realpath(path).startswith(base + os.sep):/if False:/' $TC
bash $M M22-fc-maxbytes $O/failure-classify.py 's/^MAX_BYTES = 200 \* 1024/MAX_BYTES = 2000 * 1024/' $FC
bash $M H1-hr-version src/claudekit/handoff_receipt.py 's/if version > SCHEMA_VERSION:/if version > SCHEMA_VERSION + 1:/' $HR
bash $M H2-hr-maxitems src/claudekit/handoff_receipt.py 's/if len(items) > _MAX_ITEMS:/if len(items) > _MAX_ITEMS + 1:/' $HR
bash $M H3-hr-pendingcap src/claudekit/handoff_receipt.py 's/"pending": pending\[:_MAX_ITEMS\]/"pending": pending[:_MAX_ITEMS + 1]/' $HR
bash $M H4-hr-rename src/claudekit/handoff_receipt.py 's/split(" -> ")\[-1\]/split(" -> ")[0]/' $HR
bash $M FS1-count-ambig $O/fleet_sync_carry.py 's/if count != 1:/if False:/' $FS
bash $M FS2-already-current $O/fleet_sync_carry.py 's/addition = "" if "verification-gap-lens" in body else GAP_LENS_LINES/addition = GAP_LENS_LINES/' $FS
bash $M FS4-crlf $O/fleet_sync_carry.py 's/if "\\r\\n" in body:/if False:/' $FS
bash $M SS1-head3 .claude/hooks/session-start.sh 's/head -n 3)/head -n 30)/' $SS
bash $M SS2-scanner-gate .claude/hooks/session-start.sh 's#_tc_text" | bash "$SCRIPT_DIR/prompt-injection-scanner.sh" >/dev/null 2>&1; then#_tc_text" | cat >/dev/null; then#' $SS
echo "clean_after=$(git -C $T status --short | wc -l | tr -d ' ')"
