#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C/r3/envp.sh
export PATH=$R/bin:$PATH
python3 --version > $R/out/pyver.txt 2>&1
C=$R/..
for p in tc1 tc2 hr1 fl1; do bash $C/probe/$p.sh $P > $R/out/$p.txt 2>&1; done
python3 $C/probe/ts2.py $P > $R/out/ts2.txt 2>&1
python3 $C/probe/ts1.py $P > $R/out/ts1.txt 2>&1
python3 $C/probe/fc1.py $P > $R/out/fc1.txt 2>&1
echo done > $R/out/DONE
