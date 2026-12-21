#!/bin/bash
# replay against fresh's real definitions/cassettes; canary stub proves no model call
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
F=$D/fresh; cd $D/r3
export HOME=$D/home PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$F/src ECC_HOOK_PROFILE=minimal
export CK_CLAUDE_BIN=$D/r3/lab/stub.py
unset CK_EVAL_DEFS CK_EVAL_PREREG
M=$D/r3/lab/state/marker; rm -f $M
RR() { /usr/bin/python3 $F/scripts/run-evals.py "$@"; }
t() { echo "=== $1"; shift; "$@" 2>&1 | tail -${N:-5}; echo "rc=${PIPESTATUS[0]} stub-calls=$(cat $M 2>/dev/null | wc -l | tr -d ' ')"; }
t "A replay all" RR --replay
t "B replay --json (head)" bash -c "cd $D/r3; export CK_CLAUDE_BIN HOME PYTHONPATH ECC_HOOK_PROFILE PYTHONDONTWRITEBYTECODE; /usr/bin/python3 $F/scripts/run-evals.py --replay --json | /usr/bin/python3 -c 'import json,sys; r=json.load(sys.stdin); print(sorted(r)[:8], len(r.get(\"evals\",[])))'"
t "C replay --trials 2 --k 3" RR --replay --trials 2 --k 3
t "D replay --only verifier-ground-truth" RR --replay --only verifier-ground-truth
t "E replay --only nonexistent" RR --replay --only nonexistent
cd $F
echo "=== F edit a definition (prompt) -> fail closed?"
cp evals/definitions/verifier-ground-truth.json $D/r3/vgt.orig
sed -i.bak '0,/"prompt": "/s//"prompt": "EDITED /' evals/definitions/verifier-ground-truth.json
git diff --stat | tail -1
N=8 t "F1" RR --replay --only verifier-ground-truth
git checkout -- evals/definitions/verifier-ground-truth.json; rm -f evals/definitions/*.bak
echo "=== G tamper cassette bytes"
cp evals/cassettes/verifier-ground-truth.json $D/r3/vgt.cas.orig
/usr/bin/python3 - <<'PY'
import json
p='evals/cassettes/verifier-ground-truth.json'
c=json.load(open(p)); print(sorted(c.keys()))
PY
git status --short | head
