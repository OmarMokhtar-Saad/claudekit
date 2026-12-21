#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env.sh
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E
cd $R/src
rm -f $R/trace2.json
export GIT_TRACE2_EVENT=$R/trace2.json
CK_RAW_OUTPUT=1 timeout 1800 python3 -m pytest $(cat $R/rest.txt) -q -p no:cacheprovider -m "not serial" -n 4 --dist loadfile > $R/trace2.out 2>&1
echo "exit=$?" >> $R/trace2.out
