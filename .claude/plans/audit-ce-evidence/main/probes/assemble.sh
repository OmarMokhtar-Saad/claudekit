. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
{
echo "# replay (fresh copy \$M = $M)"
echo "claudekit.__file__ proof: $(PYTHONPATH=$M/src $PY -c 'import claudekit;print(claudekit.__file__)')"
echo "Env: PYTHONPATH=\$M/src, /usr/local/bin/python3 (3.12.8, pytest 9.0.2); HOME=\$S/home or \$S/w/*home; TMPDIR=\$S/w/tmp. S=$S ; M=\$S/src. Probes: \$S/probes. <evidence> = claudekit-audit-ce/.claude/plans/audit-ce-evidence."
echo "pytest runs show rootdir \$M (or \$S/w/m2, a copy of \$M, for E-F4)."
echo
echo "| ID | Result | Excerpt | Command |"
echo "|---|---|---|---|"
cat $S/rows/[0-9]*.md
echo
[ -f $S/rows/notes.md ] && cat $S/rows/notes.md
} > $S/replay.md
