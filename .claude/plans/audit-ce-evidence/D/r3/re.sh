#!/bin/bash
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
L=$D/r3/lab
export HOME=$D/home PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$D/fresh/src ECC_HOOK_PROFILE=minimal
export CK_EVAL_DEFS=${CK_EVAL_DEFS:-$L/defs} CK_EVAL_PREREG=${CK_EVAL_PREREG:-$L/prereg} CK_CLAUDE_BIN=$L/stub.py
exec /usr/bin/python3 $D/fresh/scripts/run-evals.py "$@"
