R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export HOME=$R/home3 PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_GLOBAL=/dev/null
export PYTHONPATH=$R/r3/p/src
P=$R/r4/f7-proj; cd $P || exit 1
export CLAUDE_PROJECT_DIR=$P ECC_HOOK_PROFILE=standard TMPDIR=$R/r5
S=.claude/operations/scripts; T=.claude/state/tasks
STARTUP='{"hook_event_name":"SessionStart","source":"startup"}'
rm -rf $T; mkdir -p $T
W=$R/r5/wd; rm -rf $W; mkdir -p $W; (cd $W && git init -q && git -c user.email=a@b -c user.name=a commit -q --allow-empty -m x)
/usr/bin/python3 $S/task-checkpoint.py start good --workdir $W 2>&1 | tail -1
/usr/bin/python3 $S/task-checkpoint.py step good s1 --note n --next "do the thing" 2>&1 | tail -1
show(){
  echo "=== $1"
  echo "list:"; /usr/bin/python3 $S/task-checkpoint.py list --max 3 2>&1 | tail -2; echo "list rc=${PIPESTATUS[0]}"
  out=$(printf '%s' "$STARTUP" | bash .claude/hooks/session-start.sh 2>$R/r5/f47.err); echo "session-start rc=$?"
  echo "Unfinished-tasks header count: $(echo "$out" | grep -c 'Unfinished tasks')  'good' line count: $(echo "$out" | grep -c 'good')"
  echo "stderr lines: $(wc -l < $R/r5/f47.err); hooks.log task-checkpoint mentions: $(grep -c 'task-checkpoint' .claude/hooks/hooks.log 2>/dev/null)"
}
show "baseline: one valid open task"
echo '{"schema":1,"slug":"p2","status":"open","created":"x","steps":[]}' > $T/p2.json
show "F4 shape (schema+steps, created:x) next to the valid task"
echo '{"slug":"bad","status":"open","created":"x"}' > $T/p2.json
show "F7 shape (no schema, no steps) next to the valid task"
rm -f $T/p2.json
git -C $R/r3/p status --short | wc -l | sed 's/^/r3\/p dirty: /'
