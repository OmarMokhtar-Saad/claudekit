. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
export HOME=$S/w/dhome TMPDIR=$S/w/tmp GIT_CONFIG_GLOBAL=/dev/null
W=$S/w/d12; rm -rf $W; mkdir -p $W; cd $W; git init -q -b main; git config user.email a@b; git config user.name a
echo x > README.md; git add -A; git commit -qm base
git checkout -q -b u; mkdir -p src; echo 'x=1' > "src/café.py"; echo 'x=1' > "src/plain.py"; git add -A; git commit -qm add
echo "--- plain.py + café.py, default quotepath"
$PY $M/.claude/operations/scripts/src-no-test.py --range main..u; echo rc=$?
git rm -q src/plain.py; git commit -qm rm
echo "--- café.py only, default quotepath"
$PY $M/.claude/operations/scripts/src-no-test.py --range main..u; echo rc=$?
git config core.quotepath false
echo "--- café.py only, core.quotepath=false"
$PY $M/.claude/operations/scripts/src-no-test.py --range main..u; echo rc=$?
