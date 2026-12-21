#!/bin/bash
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D/r3
L=$PWD/lab
rv() { ./re.sh --prereg-verify "$@" 2>&1 | tail -4; echo "rc=${PIPESTATUS[0]}"; }
echo "=== A targeted: only prereg.models.opus.pass_pow_k.value = NaN / Infinity / -Infinity"
for v in NaN Infinity -Infinity; do
/usr/bin/python3 - "$v" <<'PY'
import json, sys
r = json.load(open('rep.json'))
r['prereg']['models']['opus']['pass_pow_k']['value'] = float(sys.argv[1].lower().replace('infinity', 'inf'))
json.dump(r, open('repA.json', 'w'))
PY
echo "-- $v (value now: $(grep -o '"value": [-A-Za-z0-9.]*' repA.json | head -1))"; rv repA.json
done
echo "=== B tamper evals: set a trial to fail but leave prereg block"
/usr/bin/python3 - <<'PY'
import json
r = json.load(open('rep.json'))
e = r['evals'][0]
print(sorted(e.keys()))
json.dump(r, open('repB0.json', 'w'))
PY
echo "=== C: NaN threshold locked (D4) then live run + verify"
cat > specN.json <<'EOF'
{"id":"nan1","hypothesis":"h","primary_metric":"pass_pow_k","direction":"gte","threshold":NaN,"sample_size":2,"stop_rule":"stop"}
EOF
./re.sh --prereg-lock specN.json; echo rc=$?
./re.sh --prereg $L/prereg/nan1.json --trials 2 --k 2 --json > repN.json 2>repN.err; echo "run rc=$?"; tail -4 repN.err
rv repN.json
