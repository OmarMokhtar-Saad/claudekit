#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env4.sh
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/t116
rm -rf p g
B=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/t116
S=(--store $B/p --global-store $B/g)
python3 ck.py --proof decide "${S[@]}" add --scope project --title "No merge" --rule "PR only" --quote q --keywords merge 2>&1 | tail -2
t() { echo "## $*"; python3 ck.py decide "${S[@]}" "$@" 2>&1 | tail -2 | cut -c1-140; echo "rc=${PIPESTATUS[0]}"; }
t match "merge main"
t match merge main
t match ""
t match
t match "-merge"
t match --text "merge x" "zzz"
t match --path src/x.py
t match "MERGE"
t match "   "
