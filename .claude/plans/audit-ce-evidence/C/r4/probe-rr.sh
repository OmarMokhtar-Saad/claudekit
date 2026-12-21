#!/bin/bash
# review-risk probes. Usage: bash probe-rr.sh  (runs in a throwaway git repo under r4/)
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
P=$R/r3/p
export PYTHONPATH=$P/src PYTHONDONTWRITEBYTECODE=1 HOME=$R/home3 GIT_CONFIG_GLOBAL=/dev/null
unset CLAUDE_PROJECT_DIR
RR="/usr/local/bin/python3 $P/.claude/operations/scripts/review-risk.py"
W=$R/r4/rr-repo; rm -rf $W; mkdir -p $W; cd $W
git init -q; git config user.email a@b; git config user.name a
mkdir -p docs .claude/hooks tests; echo x > install.sh; echo h > .claude/hooks/h.sh; echo d > docs/a.md; echo t > tests/test_a.py
git add -A; git commit -qm base
echo "--- A: unicode doc name (docs only, quotepath default)"
echo n > "docs/é.md"; git add -A; git commit -qm u
$RR classify --range HEAD~1..HEAD
echo "--- B: rename install.sh away (hard path)"
git mv install.sh setup2.sh; git commit -qam r
$RR classify --range HEAD~1..HEAD
echo "--- C: rename sensitive hook out"
git mv .claude/hooks/h.sh tests/h.sh; git commit -qam r2
$RR classify --range HEAD~1..HEAD
echo "--- D: docs-only add with the word 'token'"
echo "the token is here" >> docs/a.md; git commit -qam k
$RR classify --range HEAD~1..HEAD
echo "--- E: bare Files: plan"
printf 'Files:\n  `a.py`\n  `install.sh`\n' > plan.md
$RR classify --plan plan.md; echo "rc=$?"
echo "--- F: state keyed by cwd (classify at root with --risk low, lens from subdir)"
echo y > install.sh2; git add -A; git commit -qm hard
$RR classify --range HEAD~1..HEAD --risk low >/dev/null
mkdir -p sub; (cd sub; $RR lens --range HEAD~1..HEAD --round 2; echo "rc=$?")
ls sub/.claude/hooks/.state 2>&1 | head -2
echo "--- G: corrupt state shape"
echo '{"HEAD~1..HEAD": {"budget": 5, "lenses_used": 7}}' > .claude/hooks/.state/review-risk.json
$RR lens --range HEAD~1..HEAD --round 2 2>&1 | tail -2; echo "rc=${PIPESTATUS[0]}"
echo "--- H: lens round 0 and huge"
$RR lens --range HEAD~1..HEAD --round 0; echo "rc=$?"
echo "--- I: concurrent classify lost update"
rm -f .claude/hooks/.state/review-risk.json
for i in 1 2 3 4 5 6; do git commit -q --allow-empty -m e$i; done
for i in 1 2 3 4 5 6; do ($RR classify --range HEAD~$i..HEAD >/dev/null &) ; done; sleep 3
/usr/local/bin/python3 -c "import json;print(len(json.load(open('.claude/hooks/.state/review-risk.json'))),'keys of 6')"
