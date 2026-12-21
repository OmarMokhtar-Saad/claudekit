R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export HOME=$R/home3 PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_GLOBAL=/dev/null
export PYTHONPATH=$R/r3/p/src
P=$R/r4/f7-proj; rm -rf $P; mkdir -p $P; cd $P; git init -q; git config user.email a@b; git config user.name a; echo x > a.txt; git add -A; git commit -qm i; bash $R/r3/p/install.sh $P > $R/r4/f7-install.log 2>&1; echo "full install rc=$?"
export CLAUDE_PROJECT_DIR=$P ECC_HOOK_PROFILE=standard
S=.claude/operations/scripts
STARTUP='{"hook_event_name":"SessionStart","source":"startup"}'
echo "=== F7: corrupt task file, then session-start (fresh install, HOME=home3)"
mkdir -p .claude/state/tasks
printf '{"slug":"bad","status":"open","created":"x"}\n' > .claude/state/tasks/bad.json
/usr/bin/python3 $S/task-checkpoint.py list --max 3; echo "list rc=$?"
out=$(printf '%s' "$STARTUP" | bash .claude/hooks/session-start.sh 2>$R/r4/f7.err); echo "session-start rc=$?"
echo "$out" | grep -c "Unfinished tasks" | sed 's/^/unfinished-tasks header count: /'
echo "stderr lines: $(wc -l < $R/r4/f7.err)"; grep -i "warn" $R/r4/f7.err | head -2
echo "hooks.log mentions task-checkpoint: $(grep -c 'task-checkpoint' .claude/hooks/hooks.log 2>/dev/null)"
echo "=== M16: symlinked task file, guard removed vs present"
rm -f .claude/state/tasks/bad.json
M=$R/r4/m16; rm -rf $M; mkdir -p $M/outside $M/repo; cd $M/repo
git init -q; git config user.email a@b; git config user.name a; echo x > a; git add -A; git commit -qm i
export CLAUDE_PROJECT_DIR=$M/proj; mkdir -p $CLAUDE_PROJECT_DIR/.claude/state/tasks
echo keep > $M/outside/other.txt
ln -s $M/outside/newfile.json $CLAUDE_PROJECT_DIR/.claude/state/tasks/evil.json
TC=$R/r3/p/.claude/operations/scripts/task-checkpoint.py
echo "-- guard present:"; TMPDIR=$M /usr/bin/python3 $TC start evil --workdir $M/repo 2>&1 | tail -2; echo "outside/newfile.json exists: $(ls $M/outside | tr "\n" " ")"
cp $TC $M/tc-mut.py; cp $R/r3/p/.claude/operations/scripts/atomic_io.py $R/r3/p/.claude/operations/scripts/task_sysinfo.py $M/ 2>/dev/null
sed -i '' 's/if not os.path.realpath(path).startswith(base + os.sep):/if False:/' $M/tc-mut.py
echo "-- guard removed (M16 mutant):"; TMPDIR=$M /usr/bin/python3 $M/tc-mut.py start evil --workdir $M/repo 2>&1 | tail -2; echo "outside: $(ls $M/outside | tr "\n" " ")"
