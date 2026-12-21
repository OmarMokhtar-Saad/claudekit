#!/bin/bash
# source me. Builds stub lab in <root>/r3/lab
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
L=$D/r3/lab
rm -rf $L; mkdir -p $L/defs $L/state $L/prereg
export HOME=$D/home PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$D/fresh/src ECC_HOOK_PROFILE=minimal
export CK_EVAL_DEFS=$L/defs CK_EVAL_PREREG=$L/prereg CK_CLAUDE_BIN=$L/stub.py
cat > $L/stub.py <<PY
#!/usr/bin/python3
import json, os, sys
d = "$L/state"
open(os.path.join(d, "marker"), "a").write("ran\n")
sys.stdin.read()
print(json.dumps({"result": "PASSME", "total_cost_usd": 0.01}))
PY
chmod +x $L/stub.py
for e in t-eval t-eval2; do
cat > $L/defs/$e.json <<JS
{"id":"$e","description":"d","agent":"planner","tier":"most-capable","allowed_tools":"Read","fixture":"calc","prompt":"go","checks":[{"type":"regex_present","pattern":"PASSME","why":"x"}],"max_cost_usd":1.0}
JS
done
