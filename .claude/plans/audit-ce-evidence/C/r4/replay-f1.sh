R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export HOME=$R/home3 PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_GLOBAL=/dev/null
export PYTHONPATH=$R/r3/p/src
unset CLAUDE_PROJECT_DIR
echo "claudekit file: $(/usr/bin/python3 -c 'import claudekit;print(claudekit.__file__)' | sed "s#$R/##")"
P=$R/r4/f1-proj; rm -rf $P; mkdir -p $P; cd $P
git init -q; git config user.email a@b; git config user.name a; echo x > a.txt; git add -A; git commit -qm init
bash $R/r3/p/install.sh $P --minimal >$R/r4/f1-install.log 2>&1; echo "install rc=$?"
git add -A; git commit -qm installed; echo "--- clean after install: $(git status --short | wc -l) dirty"
S=.claude/operations/scripts
export CLAUDE_PROJECT_DIR=$P
/usr/bin/python3 $S/task-checkpoint.py start t1 --workdir $P >/dev/null 2>&1; echo "task start rc=$?"
/usr/bin/python3 $S/task-checkpoint.py step t1 s1 --next "next" >/dev/null 2>&1
/usr/bin/python3 $S/review-risk.py classify --range HEAD~1..HEAD >/dev/null 2>&1; echo "review-risk rc=$?"
/usr/bin/python3 $S/project-map.py build >/dev/null 2>&1; echo "project-map rc=$?"
echo "--- untracked-by-ignore after use (should be empty if runtime files were ignored):"
git status --short | head
echo "--- .gitignore lines:"; grep -n "state\|project-map" .gitignore
