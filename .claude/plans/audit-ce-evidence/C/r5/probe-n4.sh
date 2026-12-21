R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
export PYTHONPATH=$R/r3/p/src PYTHONDONTWRITEBYTECODE=1 HOME=$R/home3 GIT_CONFIG_GLOBAL=/dev/null
RR="/usr/local/bin/python3 $R/r3/p/.claude/operations/scripts/review-risk.py"
python3 -c "import sys;print('claudekit imported from', __import__('claudekit').__file__)" 2>&1 | tail -1
P=$R/r5/n4proj; rm -rf $P; mkdir -p $P/.claude/hooks/.state
export CLAUDE_PROJECT_DIR=$P
cd $R/r4/rr-repo
RNG=HEAD~1..HEAD
S=$P/.claude/hooks/.state/review-risk.json
for body in "{\"$RNG\":{\"budget\":5,\"lenses_used\":7}}" "{\"$RNG\":\"x\"}" "{\"$RNG\":{\"budget\":{\"max\":2},\"lenses_used\":7}}" "{\"$RNG\":{\"risk\":\"low\",\"lenses_used\":7}}"; do
  echo "$body" > $S
  echo "--- state: $body"
  echo "lens:"; $RR lens --range $RNG --round 2 2>&1 | tail -2; echo "rc=${PIPESTATUS[0]}"
  echo "classify:"; $RR classify --range $RNG 2>&1 | tail -2; echo "rc=${PIPESTATUS[0]}"
done
git -C $R/r3/p status --short | wc -l
