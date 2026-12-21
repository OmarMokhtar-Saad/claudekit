#!/usr/bin/env bash
# usage: lat.sh -> per profile: 5 runs of dispatch.sh PreToolUse for noop(Read) and Bash payload; prints ms list
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B
. $R/tools/env.sh
for prof in minimal standard python strict; do
  proj=$R/proj-$prof
  for kind in read bash; do
    if [ $kind = read ]; then pl='{"tool_name":"Read","tool_input":{"file_path":"/tmp/x"}}'; else pl='{"tool_name":"Bash","tool_input":{"command":"git status"}}'; fi
    ms=""
    for i in 1 2 3 4 5; do
      s=$(python3 -c 'import time;print(int(time.time()*1000))')
      printf '%s' "$pl" | ( cd $proj; HOME=$R/home CLAUDE_PROJECT_DIR=$proj ECC_HOOK_PROFILE=$prof bash $proj/.claude/hooks/dispatch.sh PreToolUse >/dev/null 2>&1 )
      e=$(python3 -c 'import time;print(int(time.time()*1000))')
      ms="$ms $((e-s))"
    done
    echo "$prof $kind rc-last=$? ms:$ms"
  done
done
