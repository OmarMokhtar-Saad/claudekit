. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
export HOME=$S/home TMPDIR=$S/w/tmp GIT_CONFIG_GLOBAL=/dev/null
unset CLAUDE_PROJECT_DIR
OPS=$M/.claude/operations/scripts
W=$S/w/c; rm -rf $W; mkdir -p $W
echo "=== handoff_receipt (C-F2)"
mkdir -p $W/hr; cd $W/hr; git init -q; echo a > foo.py; echo b > bar.py; git add -A; git -c user.email=a@b -c user.name=a commit -qm x
echo c >> bar.py; echo n > new.txt
$PY -m claudekit.handoff_receipt --root $W/hr write --goal g --next n --verify pytest >/dev/null; echo write rc=$?
$PY -c "import json;print(json.load(open('$W/hr/.claude/session-receipt.json'))['pendingChanges'])"
git status --porcelain
echo "=== quarantine_store (C-F3)"
cat > $W/q.py <<EOF
import sys; sys.path.insert(0, "$OPS")
from pathlib import Path; from datetime import date
import quarantine_store as qs
p = Path("$W/q.jsonl"); p.unlink(missing_ok=True)
qs.append_row(p, qs.make_row("t.py::a", "me", "https://x.example/1", date.today(), ["P","F","P"]))
p.write_text(p.read_text().rstrip("\n"))
qs.append_row(p, qs.make_row("t.py::b", "me", "https://x.example/2", date.today(), ["P","F","P"]))
print("lines in file:", len(p.read_text().splitlines()))
EOF
$PY $W/q.py; $PY $OPS/flake_triage.py quarantine list --store $W/q.jsonl; echo list rc=$?
echo "=== review-risk rename (C-N1)"
mkdir -p $W/rr; cd $W/rr; git init -q; git config user.email a@b; git config user.name a
mkdir -p .claude/hooks tests; echo x > install.sh; echo h > .claude/hooks/h.sh; echo t > tests/test_a.py
git add -A; git commit -qm base
git mv install.sh setup2.sh; git commit -qam r; $PY $OPS/review-risk.py classify --range HEAD~1..HEAD
git mv .claude/hooks/h.sh tests/h.sh; git commit -qam r2; $PY $OPS/review-risk.py classify --range HEAD~1..HEAD
echo "=== task-checkpoint F4 (C-F4)"
mkdir -p $W/tc/proj; cd $W/tc/proj; git init -q; git -c user.email=a@b -c user.name=a commit -q --allow-empty -m x
export CLAUDE_PROJECT_DIR=$W/tc/proj
mkdir -p .claude/state/tasks
echo '{"schema":1,"slug":"good","status":"open","created":1700000000,"work_root":"/x","prereqs":[],"steps":[{"id":"a","ts":1700000100,"status":"done","head":"h"}]}' > .claude/state/tasks/good.json
$PY $OPS/task-checkpoint.py list; echo "list (good only) rc=$?"
echo '{"schema":1,"slug":"p2","status":"open","created":"x","steps":[]}' > .claude/state/tasks/p2.json
$PY $OPS/task-checkpoint.py list 2>&1 | tail -3; echo "list (good + bad) rc=${PIPESTATUS[0]}"
