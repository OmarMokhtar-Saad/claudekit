#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
SRC=${1:-$R/src}
W=$R/work-tc2; rm -rf $W; mkdir -p $W/tmp/proj; cd $W/tmp/proj; git init -q; git -c user.email=a@b -c user.name=a commit -q --allow-empty -m x
export CLAUDE_PROJECT_DIR=$W/tmp/proj TMPDIR=$W/tmp HOME=$R/home
TC="python3 $SRC/.claude/operations/scripts/task-checkpoint.py"
run(){ echo "\$ tc $*"; $TC "$@"; echo "rc=$?"; }
run start c1 --workdir $W/tmp/proj 2>/dev/null
echo "--- 30 parallel steps"
for i in $(seq 1 30); do ( $TC step c1 p$i --note "n$i" >/dev/null 2>$W/err$i; echo $? > $W/rc$i ) & done; wait
cat $W/rc* | sort | uniq -c
python3 -c "import json;d=json.load(open('$W/tmp/proj/.claude/state/tasks/c1.json'));print('steps',len(d['steps']))"
ls -la $W/tmp/proj/.claude/state/tasks/
echo "--- corrupt"
echo '{bad' > $W/tmp/proj/.claude/state/tasks/bad.json
run resume bad
run list
run step bad x
echo '[]' > $W/tmp/proj/.claude/state/tasks/arr.json
run resume arr
echo '{"schema":1,"steps":[{"id":"a"}]}' > $W/tmp/proj/.claude/state/tasks/part.json
run resume part
run verify part
echo '{"schema":1,"slug":"p2","status":"open","created":"x","steps":[]}' > $W/tmp/proj/.claude/state/tasks/p2.json
run list
echo '{"schema":1,"slug":"p3","status":"open","created":1,"steps":[{"id":"a","ts":"zz","status":"done","head":"h"}]}' > $W/tmp/proj/.claude/state/tasks/p3.json
run list
echo "--- symlinked slug"
ln -s /etc/hosts $W/tmp/proj/.claude/state/tasks/lnk.json
run resume lnk
run step lnk s
echo "--- unicode note / huge"
run step c1 u1 --note "héllo ✓ 日本" --next "$(python3 -c 'print("x"*200000)')"
run list --max 5 | cut -c1-200
echo "--- git head none: workdir not git"
mkdir -p $W/tmp/nogit
run start ng --workdir $W/tmp/nogit 2>/dev/null
run step ng s1
echo "--- workdir deleted after start"
mkdir -p $W/tmp/gone; (cd $W/tmp/gone; git init -q; git -c user.email=a@b -c user.name=a commit -q --allow-empty -m x)
run start gn --workdir $W/tmp/gone 2>/dev/null
rm -rf $W/tmp/gone
run resume gn
run verify gn
