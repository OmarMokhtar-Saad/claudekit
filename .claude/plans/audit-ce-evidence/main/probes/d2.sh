. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/env.sh
export HOME=$S/w/dhome TMPDIR=$S/w/tmp GIT_CONFIG_GLOBAL=/dev/null
unset CLAUDE_PROJECT_DIR ECC_HOOK_PROFILE
CK() { $PY -c 'import sys; from claudekit.cli.main import main; sys.exit(main())' "$@"; }
P=$S/w/dproj; rm -rf $P; mkdir -p $P; cd $P; git init -q
bash $M/install.sh $P --yes >$S/w/d-install.log 2>&1; echo "install rc=$?"
echo "=== D1 doctor --json summary vs checks[]"
CK doctor --json . > $S/w/d1.json 2>/dev/null; echo "doctor rc=$?"
$PY - <<EOF
import json
d = json.load(open("$S/w/d1.json"))
print("summary", d["summary"], "len(checks)=", len(d["checks"]), "warn in checks[]=", sum(1 for c in d["checks"] if c.get("status") == "warn"))
EOF
echo "=== D2 doctor crash on wrong-typed / non-UTF-8 config"
cp .claude/hooks/config.json $S/w/config.json.orig; cp .claude/settings.json $S/w/settings.json.orig
echo '[]' > .claude/hooks/config.json
CK doctor . 2>&1 | tail -2 | cut -c1-160; echo "[] config rc=${PIPESTATUS[0]}"
echo '{"project":[]}' > .claude/hooks/config.json
CK doctor . 2>&1 | tail -1 | cut -c1-160; echo "project-list rc=${PIPESTATUS[0]}"
cp $S/w/config.json.orig .claude/hooks/config.json
printf '\xff\xfe\x00bad' > .claude/settings.json
CK doctor . 2>&1 | tail -1 | cut -c1-160; echo "non-utf8 settings rc=${PIPESTATUS[0]}"
