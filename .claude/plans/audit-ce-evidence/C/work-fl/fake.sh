#!/bin/bash
n=$(cat $FAKE_N 2>/dev/null || echo 0); n=$((n+1)); echo $n > $FAKE_N
c=${FAKE_PAT:0:1}; FAKE_PAT=${FAKE_PAT:1}
ch=$(echo "$FAKE_PAT_ALL" | cut -c$n)
if [ "$ch" = "P" ]; then echo "1 passed in 0.01s"; exit 0; else echo "FAILED t.py::test_x - assert 0"; echo "1 failed in 0.01s"; exit 1; fi
