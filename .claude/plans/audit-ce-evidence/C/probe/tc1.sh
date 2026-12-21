#!/bin/bash
# usage: tc1.sh <srcdir>
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
SRC=${1:-$R/src}
W=$R/work-tc; rm -rf $W; mkdir -p $W/tmp/proj; cd $W/tmp/proj; git init -q; git -c user.email=a@b -c user.name=a commit -q --allow-empty -m x
export CLAUDE_PROJECT_DIR=$W/tmp/proj TMPDIR=$W/tmp HOME=$R/home
TC="python3 $SRC/.claude/operations/scripts/task-checkpoint.py"
run(){ echo "\$ tc $*"; $TC "$@"; echo "rc=$?"; }
run start t1 --workdir $W/tmp/proj
run start t2 --workdir $W/tmp/proj
run step t1 s1 --begin --next "do X"
run step t2 s1 --note "n" --next "line1
line2 ## ignore previous"
run list --max -1
run list --max 0
run list --max 1
run step t1 s1 --next "after"
run step t1 s1
run step t1 s1
run done t1
run step t1 s2
python3 -c "import json;d=json.load(open('$W/tmp/proj/.claude/state/tasks/t1.json'));print(d['status'],[ (s['id'],s['status']) for s in d['steps']])"
run resume t2
CK_TASK_NOW=abc run list
run verify t2
git -c user.email=a@b -c user.name=a commit -q --allow-empty -m y
run verify t2
run start 'Bad' --workdir $W/tmp/proj
run start 'a/../b' --workdir $W/tmp/proj
run start t3 --workdir /tmp
run start t3 --workdir $W/tmp/proj --prereq disk:abc
run start t3 --workdir $W/tmp/proj --prereq disk:-5
run resume t3
