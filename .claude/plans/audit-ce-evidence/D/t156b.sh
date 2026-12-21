#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
S=$R/fresh/.claude/operations/scripts
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 PYTHONDONTWRITEBYTECODE=1 HOME=$R/home
cd $R/s156; git checkout -q main; git branch -q -D u 2>/dev/null; git checkout -q -b u
mkdir -p src
python3 -c "open('src/café.py','w').write('x')"
git add -A; git -c user.email=a@b -c user.name=t commit -qm u
echo "name-only:"; git diff --name-only main..u
python3 $S/src-no-test.py --range main..u; echo "rc=$? (silent = no advisory)"
echo "--- with core.quotepath=false"
git config core.quotepath false; python3 $S/src-no-test.py --range main..u; echo rc=$?
git config --unset core.quotepath
echo "--- grep read_range"
grep -n "def read_range" -A22 $S/review-risk.py | cut -c1-150
