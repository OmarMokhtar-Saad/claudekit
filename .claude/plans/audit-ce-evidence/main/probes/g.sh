. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
D=$S/w; export HOME=$D/home; cd $D/lock
inst() { ( cd $M && bash install.sh "$1" --yes --minimal ) >out.log 2>&1; echo "rc=$?"; }
fresh() { rm -rf "$1"; mkdir -p "$1"; }
sleep 600 & HOLD=$!; trap 'kill $HOLD 2>/dev/null' EXIT
echo "HOLD(takeover live pid)=$HOLD"
fresh pG; mkdir pG/.claude.install.lock pG/.claude.install.lock.takeover; echo 999999 > pG/.claude.install.lock/pid; echo $HOLD > pG/.claude.install.lock.takeover/pid
inst $D/lock/pG; grep -i "pid" out.log | cut -c1-200; ls -A pG
# D10: live-but-unrelated pid in a lock => permanent refuse
fresh pK; mkdir pK/.claude.install.lock; echo $HOLD > pK/.claude.install.lock/pid
inst $D/lock/pK; grep -i "pid\|lock" out.log | head -3 | cut -c1-200
