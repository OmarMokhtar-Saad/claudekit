. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
export HOME=$S/w/dhome TMPDIR=$S/w/tmp GIT_CONFIG_GLOBAL=/dev/null ECC_HOOK_PROFILE=minimal
mkdir -p $HOME $S/w/d/lab/state $S/w/d/lab/prereg $S/w/d/lab/defs; cd $S/w/d
cat > lab/stub.py <<EOF
#!/usr/local/bin/python3
import json, os, sys
open("$S/w/d/lab/state/marker", "a").write("ran\n")
sys.stdin.read()
print(json.dumps({"result": "PASSME", "total_cost_usd": 0.01}))
EOF
chmod +x lab/stub.py; rm -f lab/state/marker
export CK_CLAUDE_BIN=$S/w/d/lab/stub.py
unset CK_EVAL_DEFS CK_EVAL_PREREG
echo "claudekit=$($PY -c 'import claudekit;print(claudekit.__file__)')"
echo "=== D17 --replay on committed cassettes"
$PY $M/scripts/run-evals.py --replay 2>&1 | tail -4 | cut -c1-200; echo "rc=${PIPESTATUS[0]} stub-calls=$(cat lab/state/marker 2>/dev/null | wc -l | tr -d ' ')"
echo "=== D18 --replay --json"
$PY $M/scripts/run-evals.py --replay --json 2>/dev/null | head -c 120; echo
echo "=== D16/D4 NaN threshold lock"
export CK_EVAL_PREREG=$S/w/d/lab/prereg
cat > specN.json <<'EOF'
{"id":"nan1","hypothesis":"h","primary_metric":"pass_pow_k","direction":"gte","threshold":NaN,"sample_size":2,"stop_rule":"stop"}
EOF
$PY $M/scripts/run-evals.py --prereg-lock specN.json 2>&1 | tail -2; echo "lock rc=${PIPESTATUS[0]}"
grep -o '"threshold": [A-Za-z0-9.-]*' lab/prereg/nan1.json | head -1
