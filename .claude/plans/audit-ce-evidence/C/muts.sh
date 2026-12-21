#!/bin/bash
M=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/mut.sh
O=.claude/operations/scripts
AIO="tests/test_atomic_io.py tests/test_atomic_io_modes.py tests/test_atomic_io_review_fixes.py"
QS="tests/test_quarantine_store.py tests/test_quarantine_add.py"
TS="tests/test_tri_state_outcome.py tests/test_tri_state_parsers.py tests/test_tri_state_hardening.py"
TC="tests/test_task_checkpoint.py tests/test_task_checkpoint_cli.py tests/test_session_start_resume.py"
RR="tests/test_review_risk.py tests/test_review_lenses.py"
PM="tests/test_project_map.py tests/test_project_map_binary.py tests/test_project_map_budget.py"
FC="tests/test_failure_classify.py tests/test_failure_classify_wiring.py"
FT="tests/test_flake_triage.py tests/test_quarantine_add.py tests/test_fleet_skill_phase_a.py"
$M M2-secret-mode $O/atomic_io.py 's/(0o600 if secret else 0o644)/(0o644 if secret else 0o644)/' $AIO
$M M3-flock-shared $O/atomic_io.py 's/fcntl.LOCK_EX | fcntl.LOCK_NB/fcntl.LOCK_SH | fcntl.LOCK_NB/' $AIO tests/test_task_checkpoint.py
$M M4-lock-timeout $O/atomic_io.py 's/if time.monotonic() >= deadline:/if False:/' $AIO tests/test_task_checkpoint.py
$M M5-nofollow-tmp $O/atomic_io.py 's/ | getattr(os, "O_NOFOLLOW", 0), request)/, request)/' $AIO
$M M6-q-dash $O/quarantine_store.py 's/if test.startswith("-"):/if False:/' $QS tests/test_flake_triage.py
$M M7-q-https $O/quarantine_store.py 's/parsed.scheme != "https"/parsed.scheme not in ("https","http")/' $QS
$M M8-q-newest $O/quarantine_store.py 's/row\["date"\] >= cur\["date"\]/row["date"] > cur["date"]/' $QS
$M M9-q-expiry $O/quarantine_store.py 's/.days > max_age_days/.days >= max_age_days/' $QS
$M M10-tri-errors $O/tri_state_outcome.py 's/if c.failed + c.errors > 0:/if c.failed > 0:/' $TS
$M M11-tri-pass $O/tri_state_outcome.py 's/    if c.passed >= 1:$/    if True:/' $TS
$M M12-tri-rcneg $O/tri_state_outcome.py 's/if exit_code < 0:/if False:/' $TS
$M M13-flake-all-fail $O/flake_triage.py 's/elif all(o == "fail" for o in outcomes):/elif any(o == "fail" for o in outcomes):/' $FT
$M M14-flake-runs $O/flake_triage.py 's/if runs < 2:/if runs < 1:/' $FT
$M M15-tc-dotdot $O/task-checkpoint.py 's/ or ".." in slug:/:/' $TC
$M M16-tc-symlink $O/task-checkpoint.py 's/if not os.path.realpath(path).startswith(base + os.sep):/if False:/' $TC
$M M17-rr-size-large $O/review-risk.py 's/if len(paths) >= 15:/if len(paths) >= 16:/' $RR
$M M18-rr-mediums $O/review-risk.py 's/len(mediums) >= 2/len(mediums) >= 3/' $RR
$M M19-pm-symlink $O/project-map.py 's/ or os.path.islink(full)//' $PM
$M M20-pm-binary $O/project-map.py 's/if b"\\0" in data\[:HEAD_BYTES\]:/if False:/' $PM
$M M21-fc-import $O/failure-classify.py 's/ModuleNotFoundError|ImportError|Cannot find module/ModuleNotFoundError/' $FC
$M M22-fc-maxbytes $O/failure-classify.py 's/^MAX_BYTES = 200 \* 1024/MAX_BYTES = 2000 * 1024/' $FC
