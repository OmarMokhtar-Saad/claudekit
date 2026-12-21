#!/bin/bash
# replay engine on a copy whose operations/scripts is reverted to the #149 state (cassettes then match)
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
W=$D/r3/fcopy; rm -rf $W; mkdir -p $W
cp -R $D/fresh/. $W/ && rm -rf $W/.git $W/scripts/__pycache__
rm -rf $W/.claude/operations/scripts; mkdir -p $W/.claude/operations
(cd $D/clone && git archive 031c72b9 .claude/operations/scripts) | tar -x -C $W
export HOME=$D/home PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$W/src ECC_HOOK_PROFILE=minimal
export CK_CLAUDE_BIN=$D/r3/lab/stub.py; unset CK_EVAL_DEFS CK_EVAL_PREREG
/usr/bin/python3 -c "import claudekit;print(claudekit.__file__)"
M=$D/r3/lab/state/marker; rm -f $M
RR() { /usr/bin/python3 $W/scripts/run-evals.py "$@"; }
t() { echo "=== $1"; shift; "$@" 2>&1 | tail -${N:-4}; echo "rc=${PIPESTATUS[0]} stub-calls=$(cat $M 2>/dev/null | wc -l | tr -d ' ')"; }
t "A replay all" RR --replay
t "C replay --trials 2 --k 3" RR --replay --trials 2 --k 3
N=7 t "C2 replay --trials 2 --k 3 --json shape" bash -c "/usr/bin/python3 $W/scripts/run-evals.py --replay --trials 2 --k 3 --json 2>/dev/null | /usr/bin/python3 -c 'import json,sys; r=json.load(sys.stdin); e=r[\"evals\"][0]; print({k:e[k] for k in (\"trials\",\"passes\",\"k\",\"pass_at_k\",\"pass_pow_k\")})'"
echo "=== D prompt edit invalidates"
echo "x" >> $W/.claude/agents/verifier.md; t "D1" RR --replay --only verifier-ground-truth; cp $D/fresh/.claude/agents/verifier.md $W/.claude/agents/verifier.md
echo "=== E tamper cassette response so checks must fail (response -> garbage)"
/usr/bin/python3 - <<PY
import json
p="$W/evals/cassettes/verifier-ground-truth.json"
c=json.load(open(p)); print({k:(type(v).__name__) for k,v in c['response'].items()} if isinstance(c['response'],dict) else type(c['response']))
for k in ('result',):
    if k in c['response']: c['response'][k]='tampered'
json.dump(c,open(p,'w'),indent=2)
PY
t "E1" RR --replay --only verifier-ground-truth
echo "=== F inject refusal"; t "F1" RR --inject refusal
