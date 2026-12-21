#!/bin/bash
# install.sh lock/sweep/takeover behaviour matrix. Each case uses a fresh project dir.
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/w
export HOME=$D/home
cd $D/lock
inst() { ( cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/src && bash install.sh "$1" --yes --minimal ) >out.log 2>&1; echo "rc=$?"; }
fresh() { rm -rf "$1"; mkdir -p "$1"; }
sleep 600 & HOLD=$!
trap 'kill $HOLD 2>/dev/null' EXIT

echo "=== A live holder pid -> refuse, lock untouched"
fresh pA; mkdir pA/.claude.install.lock; echo $HOLD > pA/.claude.install.lock/pid
inst $D/lock/pA; tail -2 out.log | cut -c1-160; ls -A pA; cat pA/.claude.install.lock/pid

echo "=== B dead holder pid -> takeover, no leftovers"
fresh pB; mkdir pB/.claude.install.lock; echo 999999 > pB/.claude.install.lock/pid
inst $D/lock/pB; ls -A pB

echo "=== C pid-less young lock -> refuse"
fresh pC; mkdir pC/.claude.install.lock
inst $D/lock/pC; tail -1 out.log | cut -c1-160; ls -A pC

echo "=== D pid-less old lock -> takeover"
fresh pD; mkdir pD/.claude.install.lock; touch -t 202001010000 pD/.claude.install.lock
inst $D/lock/pD; ls -A pD

echo "=== E leftover staging/stale/takeover dirs swept"
fresh pE; mkdir pE/.claude.staging.1 pE/.claude.install.lock.stale.5 pE/.claude.install.lock.takeover pE/.claude.install.lock.takeover.stale.9
echo x > pE/.claude.staging.1/f
inst $D/lock/pE; ls -A pE

echo "=== F dead holder + leftover takeover mutex with dead pid"
fresh pF; mkdir pF/.claude.install.lock pF/.claude.install.lock.takeover; echo 999999 > pF/.claude.install.lock/pid; echo 999998 > pF/.claude.install.lock.takeover/pid
inst $D/lock/pF; ls -A pF

echo "=== G dead holder + takeover mutex held by LIVE pid -> refuse"
fresh pG; mkdir pG/.claude.install.lock pG/.claude.install.lock.takeover; echo 999999 > pG/.claude.install.lock/pid; echo $HOLD > pG/.claude.install.lock.takeover/pid
inst $D/lock/pG; tail -1 out.log | cut -c1-160; ls -A pG

echo "=== H pid file contains garbage"
fresh pH; mkdir pH/.claude.install.lock; echo "abc; touch $D/lock/PWNED" > pH/.claude.install.lock/pid; touch -t 202001010000 pH/.claude.install.lock
inst $D/lock/pH; ls -A pH; ls $D/lock/PWNED 2>&1 | head -1

echo "=== I lock is a regular FILE"
fresh pI; echo x > pI/.claude.install.lock
inst $D/lock/pI; tail -2 out.log | cut -c1-160; ls -A pI

echo "=== J lock is a symlink to dir outside"
fresh pJ; mkdir -p outJ; echo 999999 > outJ/pid; ln -s $D/lock/outJ pJ/.claude.install.lock
inst $D/lock/pJ; ls -A pJ; ls -A outJ
