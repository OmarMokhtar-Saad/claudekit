R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export PYTHONPATH=$R/r3/p/src PYTHONDONTWRITEBYTECODE=1 HOME=$R/home3 GIT_CONFIG_GLOBAL=/dev/null
unset CLAUDE_PROJECT_DIR
RR="/usr/local/bin/python3 $R/r3/p/.claude/operations/scripts/review-risk.py"
cd $R/r4/rr-repo; rm -rf .claude/hooks/.state sub
$RR classify --range HEAD~1..HEAD --risk low | head -2
echo "root round3:"; $RR lens --range HEAD~1..HEAD --round 3; echo rc=$?
mkdir sub; cd sub
echo "subdir round3:"; $RR lens --range HEAD~1..HEAD --round 3; echo rc=$?
cd ..
echo "round 0:"; $RR lens --range HEAD~1..HEAD --round 0; echo rc=$?
echo "round -1 / prompt bad range:"; $RR prompt --lens security --range "--output=x"; echo rc=$?
