#!/usr/bin/env bash
# usage: pre.sh <proj> <profile> <json-payload>   -> prints rc, stderr, stdout
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B
proj=$R/$1; prof=$2; payload=$3
cd $proj; out=$(printf '%s' "$payload" | HOME=$R/home CLAUDE_PROJECT_DIR=$proj ECC_HOOK_PROFILE=$prof bash $proj/.claude/hooks/dispatch.sh PreToolUse 2>$R/tools/err.$$); rc=$?
echo "rc=$rc stderr=[$(cat $R/tools/err.$$ | head -c 1500)] stdout=[$(printf %s "$out"|head -c 300)]"; rm -f $R/tools/err.$$
