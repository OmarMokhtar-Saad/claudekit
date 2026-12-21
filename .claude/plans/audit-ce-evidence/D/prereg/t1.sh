#!/bin/bash
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
cd $D/prereg; rm -rf rec; mkdir rec; export CK_EVAL_PREREG=$D/prereg/rec CLAUDEKIT_HOME=$D/src
RE="python3 $D/src/scripts/run-evals.py"
good='{"id":"h1","hypothesis":"x","primary_metric":"pass_at_k","direction":"gte","threshold":0.5,"sample_size":2,"stop_rule":"stop at cost"}'
echo "$good" > good.json
echo "--- lock good"; $RE --prereg-lock good.json; echo rc=$?
echo "--- lock again"; $RE --prereg-lock good.json; echo rc=$?
echo "--- NaN threshold"; echo "$good" | sed 's/"h1"/"h2"/; s/0.5/NaN/' > nan.json; $RE --prereg-lock nan.json; echo rc=$?; head -c 600 rec/h2.json 2>/dev/null
echo "--- Infinity threshold"; echo "$good" | sed 's/"h1"/"h3"/; s/0.5/Infinity/' > inf.json; $RE --prereg-lock inf.json; echo rc=$?
echo "--- sample 1e5 (float)"; echo "$good" | sed 's/"h1"/"h4"/; s/"sample_size":2/"sample_size":1e5/' > f.json; $RE --prereg-lock f.json; echo rc=$?
echo "--- sample 10**30"; echo "$good" | sed 's/"h1"/"h5"/; s/"sample_size":2/"sample_size":1000000000000000000000000000000/' > f2.json; $RE --prereg-lock f2.json; echo rc=$?
echo "--- empty file"; : > e.json; $RE --prereg-lock e.json; echo rc=$?
echo "--- array"; echo '[1]' > a.json; $RE --prereg-lock a.json; echo rc=$?
echo "--- dir as spec"; $RE --prereg-lock rec; echo rc=$?
echo "--- no value"; $RE --prereg-lock; echo rc=$?
echo "--- unicode"; echo "$good" | sed 's/"h1"/"h6"/; s/"x"/"\\u00e9\\ud83d\\ude00 日本"/' > u.json; $RE --prereg-lock u.json; echo rc=$?
echo "--- lone surrogate"; echo "$good" | sed 's/"h1"/"h7"/; s/"x"/"\\ud800"/' > s.json; $RE --prereg-lock s.json; echo rc=$?; ls rec
echo "--- --only with lock"; $RE --prereg-lock good.json --only planner-delivers-artifacts; echo rc=$?
