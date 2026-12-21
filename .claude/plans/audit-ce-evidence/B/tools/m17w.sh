#!/usr/bin/env bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/B
cd $R/src
$R/tools/mut.sh M17w-branch-remote-skip-wide .claude/hooks/git_state_victims.py 'if "-r" in args or "--remotes" in longs or "r" in shorts:' 'if False:' $(cat $R/logs/m17w.files) tests/test_concurrency_guard.py tests/test_hook_delivery.py tests/test_hook_inventory.py tests/test_hook_count.py
echo DONE
