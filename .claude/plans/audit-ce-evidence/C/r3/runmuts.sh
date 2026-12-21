#!/bin/bash
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/r3
O=.claude/operations/scripts
AIO="tests/test_atomic_io.py tests/test_atomic_io_modes.py tests/test_atomic_io_review_fixes.py"
./mut3.sh CANARY-M3-flock-shared $O/atomic_io.py 's/fcntl.LOCK_EX | fcntl.LOCK_NB/fcntl.LOCK_SH | fcntl.LOCK_NB/' $AIO tests/test_task_checkpoint.py
./mut3.sh M2-secret-mode $O/atomic_io.py 's/(0o600 if secret else 0o644)/(0o644 if secret else 0o644)/' $AIO
./mut3.sh M5-nofollow-tmp $O/atomic_io.py 's/ | getattr(os, "O_NOFOLLOW", 0), request)/, request)/' $AIO
./mut3.sh M16-tc-symlink $O/task-checkpoint.py 's/if not os.path.realpath(path).startswith(base + os.sep):/if False:/' tests/test_task_checkpoint.py tests/test_task_checkpoint_cli.py tests/test_session_start_resume.py
./mut3.sh M22-fc-maxbytes $O/failure-classify.py 's/^MAX_BYTES = 200 \* 1024/MAX_BYTES = 2000 * 1024/' tests/test_failure_classify.py tests/test_failure_classify_wiring.py
