#!/bin/bash
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D/r3
L=$PWD/lab; P=$L/prereg/s1.json
cp $P s1.orig
rv() { ./re.sh --prereg-verify "$@" 2>&1 | tail -${N:-6}; echo "rc=${PIPESTATUS[0]}"; }
echo "=== 0 baseline"; rv rep.json
echo "=== 1 edited threshold in record (0.8 -> 0.1)"; sed 's/"threshold": 0.8/"threshold": 0.1/' s1.orig > $P; rv rep.json; cp s1.orig $P
echo "=== 2 edited report's embedded spec threshold"
/usr/bin/python3 - <<'PY'
import json
r=json.load(open('rep.json')); r['prereg']['spec']['threshold']=0.1; json.dump(r,open('rep2.json','w'))
PY
rv rep2.json
echo "=== 2b flipped verdict in report"
/usr/bin/python3 - <<'PY'
import json
r=json.load(open('rep.json'))
for m in r['prereg']['models'].values():
    for k in m.values():
        if isinstance(k,dict) and 'verdict' in k: k['verdict']='NOT_CONFIRMED'
json.dump(r,open('rep2b.json','w'))
PY
rv rep2b.json
echo "=== 3 edited eval definition after lock (checks)"
cp lab/defs/t-eval.json t-eval.orig; sed -i.bak 's/PASSME/PASSMEX/' lab/defs/t-eval.json; rv rep.json; cp t-eval.orig lab/defs/t-eval.json; rm -f lab/defs/t-eval.json.bak
echo "=== 4 missing lock"; mv $P s1.moved; rv rep.json; mv s1.moved $P
echo "=== 5 NaN in record threshold"; sed 's/"threshold": 0.8/"threshold": NaN/' s1.orig > $P; rv rep.json; cp s1.orig $P
echo "=== 6 NaN in report value"; sed 's/"value": 1.0/"value": NaN/' rep.json > rep6.json; grep -c NaN rep6.json; rv rep6.json
echo "=== 7 report w/o prereg"; echo '{"results":[]}' > rep7.json; rv rep7.json
echo "=== 8 garbage report"; echo 'nope' > rep8.json; rv rep8.json
echo "=== 9 missing report"; rv nonexist.json
echo "=== 10 no value"; rv
