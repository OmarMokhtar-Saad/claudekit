. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
export HOME=$S/home TMPDIR=$S/w/tmp GIT_CONFIG_GLOBAL=/dev/null
unset CLAUDE_PROJECT_DIR; export ECC_HOOK_PROFILE=standard
P=$S/w/gi-proj; rm -rf $P; mkdir -p $P; cd $P
git init -q; git config user.email a@b; git config user.name a; echo x > a.txt; git add -A; git commit -qm init
bash $M/install.sh $P --minimal >$S/w/gi-install.log 2>&1; echo "install rc=$? claudekit=$($PY -c 'import claudekit;print(claudekit.__file__)')"
git add -A; git commit -qm installed; echo "clean after install: $(git status --short | wc -l) dirty"
export CLAUDE_PROJECT_DIR=$P
hook(){ echo "{\"hook_event_name\":\"PostToolUse\",\"session_id\":\"sx\",\"tool_name\":\"$2\",\"tool_input\":{\"file_path\":\"/p/a.py\"}}" | $PY $M/.claude/hooks/$1 >/dev/null 2>&1; }
for i in 1 2 3; do hook read-dedupe.py Read; hook loop-detect.py Read; done
for h in delegate-nudge memory-first batch-reads-nudge context-budget-gate; do [ -f $M/.claude/hooks/$h.py ] && hook $h.py Read; done
S2=.claude/operations/scripts
$PY $S2/task-checkpoint.py start t1 --workdir $P >/dev/null 2>&1; echo "task start rc=$?"
mkdir -p .claude/state/tasks; [ -f .claude/state/tasks/t1.json ] || echo '{"id":"t1"}' > .claude/state/tasks/t1.json
$PY $S2/task-checkpoint.py step t1 s1 --next next >/dev/null 2>&1
$PY $S2/review-risk.py classify --range HEAD~1..HEAD >/dev/null 2>&1; echo "review-risk rc=$?"
$PY $S2/project-map.py build >/dev/null 2>&1; echo "project-map rc=$?"
echo "--- untracked after use:"; git status --short -uall | sed 's/^/  /'
echo "--- .gitignore:"; cat .gitignore | tr '\n' '|'; echo
