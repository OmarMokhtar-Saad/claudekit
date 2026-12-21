#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
SRC=${1:-$R/src}
W=$R/work-hr; rm -rf $W; mkdir -p $W/p; cd $W/p; git init -q
echo a > foo.py; echo b > bar.py; git add -A; git -c user.email=a@b -c user.name=a commit -qm x
echo changed >> foo.py; echo c >> bar.py; echo n > new.txt; echo n > "sp ace.txt"
export HOME=$R/home
echo "--- with PYTHONPATH=src"
PYTHONPATH=$SRC/src python3 -m claudekit.handoff_receipt --root $W/p write --goal g --next n --verify "pytest"; echo rc=$?
python3 -c "import json;print(json.load(open('$W/p/.claude/session-receipt.json'))['pendingChanges'])"
echo "--- without package on path (installed project, no pip)"
cd $W/p; env -u PYTHONPATH python3 -m claudekit.handoff_receipt validate; echo rc=$?
echo "--- installed project copy"
cd $R/proj-standard; env -u PYTHONPATH python3 -m claudekit.handoff_receipt validate; echo rc=$?
ls $R/proj-standard/.claude | head -20; find $R/proj-standard -name "handoff_receipt*" | head
PYTHONPATH=$SRC/src python3 -m claudekit.handoff_receipt --root $W/p write --goal g --status BOGUS; echo rc=$?
PYTHONPATH=$SRC/src python3 -m claudekit.handoff_receipt --root $W/p write --goal "$(printf 'a\nb')" --next "x"; echo rc=$?
cat $W/p/.claude/session-receipt.json | head -5
ls -la $W/p/.claude/
