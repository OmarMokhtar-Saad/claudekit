#!/bin/bash
# Kill install.sh mid-run with each signal; report what remains.
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/w
export HOME=$D/home
cd $D/lock
for SIG in INT TERM HUP QUIT KILL; do
  P=$D/lock/sig-$SIG; rm -rf $P; mkdir -p $P/.claude; echo keepme > $P/.claude/USER_FILE
  ( cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/src && exec bash install.sh $P --yes --force ) >sig-$SIG.log 2>&1 &
  PID=$!
  for i in $(seq 1 400); do
    if ls -d $P/.claude.staging.* >/dev/null 2>&1; then break; fi; sleep 0.05
  done
  sleep 0.3
  kill -$SIG $PID 2>/dev/null
  wait $PID 2>/dev/null; rc=$?
  echo "=== $SIG rc=$rc"; ls -A $P; [ -f $P/.claude/USER_FILE ] && echo "USER_FILE intact" || echo "USER_FILE GONE (swap happened or lost)"
  ls -d $P/.claude.bak-* 2>/dev/null | head -2
  tail -2 sig-$SIG.log | cut -c1-200
done
