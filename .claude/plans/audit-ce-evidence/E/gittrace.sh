#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env.sh
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E
cd $R/src
rm -f $R/trace.json
export GIT_TRACE2_EVENT=$R/trace.json
CK_RAW_OUTPUT=1 timeout 2400 python3 -m pytest $(cat $R/gitfiles.txt) -q -p no:cacheprovider -m "not serial" -n 4 --dist loadfile > $R/gittrace.out 2>&1
echo "exit=$?" >> $R/gittrace.out
