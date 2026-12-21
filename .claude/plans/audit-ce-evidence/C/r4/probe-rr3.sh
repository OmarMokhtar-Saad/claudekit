R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export PYTHONPATH=$R/r3/p/src PYTHONDONTWRITEBYTECODE=1 HOME=$R/home3 GIT_CONFIG_GLOBAL=/dev/null
unset CLAUDE_PROJECT_DIR
RR="/usr/local/bin/python3 $R/r3/p/.claude/operations/scripts/review-risk.py"
cd $R/r4/rr-repo; rm -rf .claude/hooks/.state sub
G=$(git log --format=%h --grep='^hard$'); RG="$G~1..$G"; echo range $RG
$RR classify --range $RG --json
$RR classify --range $RG --risk low --json
echo "root round3 (owner low => budget 2):"; $RR lens --range $RG --round 3; echo rc=$?
mkdir sub; cd sub
echo "subdir round3:"; $RR lens --range $RG --round 3; echo rc=$?
