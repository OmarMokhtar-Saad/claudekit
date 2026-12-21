#!/usr/bin/env bash
# usage: cg.sh <repo-dir> <hookdir> <command>  -> run concurrency-guard through python in repo; print rc + first stderr line
repo=$1; hookdir=$2; cmd=$3
payload=$(python3 -c 'import json,sys;print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "$cmd")
cd "$repo"
err=$(printf '%s' "$payload" | ECC_HOOK_PROFILE=${PROF:-standard} CLAUDE_PROJECT_DIR=$repo python3 "$hookdir/concurrency-guard.py" 2>&1 >/dev/null); rc=$?
printf 'rc=%s %-60s | %s\n' "$rc" "$cmd" "$(printf '%s' "$err" | head -1 | cut -c1-110)"
