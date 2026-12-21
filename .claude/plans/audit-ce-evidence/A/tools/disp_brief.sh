#!/bin/bash
# usage: disp_brief.sh <proj>   (all output stays under <root>)
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A
P=$1
export HOME=$R/home PYTHONPATH=$R/fresh/src CLAUDE_PROJECT_DIR=$P PYTHONDONTWRITEBYTECODE=1
cd "$P"
GOOD='## Objective\nx\n## Done when\ny\n## Scope\nz\n## Report\nat most 300 words'
for prof in strict standard; do
  for pr in 'hi' "$GOOD"; do
    printf '{"hook_event_name":"PreToolUse","tool_name":"Agent","session_id":"d","tool_input":{"prompt":"%s","subagent_type":"code-reviewer"}}' "$pr" \
      | ECC_HOOK_PROFILE=$prof bash .claude/hooks/dispatch.sh PreToolUse >$R/disp.out 2>$R/disp.err
    echo "profile=$prof prompt=${pr:0:8} rc=$? err=$(head -c 110 $R/disp.err)"
  done
done
