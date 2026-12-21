#!/bin/bash
D=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
cd $D/doc; rm -rf w; mkdir w; cd w
CK=$D/ck.sh
chk() { # name path flags...
  n=$1; shift
  $CK doctor "$@" --json >o.json 2>e.txt; rc=$?
  python3 -c "
import json,sys
try:
    d=json.load(open('o.json')); print('$n rc=$rc valid-json ok=%s exit_code=%s checks=%d summary=%s' % (d.get('ok'),d.get('exit_code'),len(d.get('checks',[])),d.get('summary')))
except Exception as e: print('$n rc=$rc INVALID JSON', repr(e)[:80], open('o.json').read()[:100].replace(chr(10),' '))
"; head -c 160 e.txt | head -2
}
mkdir empty; chk empty empty
chk nonexistent nonexistent_dir
echo x > afile; chk file-path afile
cp -R $D/proj-standard bad1; echo '{not json' > bad1/.claude/settings.json; chk bad-settings bad1
cp -R $D/proj-standard bad2; : > bad2/.claude/settings.json; chk empty-settings bad2
cp -R $D/proj-standard bad3; rm -rf bad3/.claude/hooks; chk no-hooks bad3
cp -R $D/proj-standard bad4; echo '{not json' > bad4/.claude/hooks/config.json; chk bad-config bad4
cp -R $D/proj-standard bad5; echo '[]' > bad5/.claude/hooks/config.json; chk list-config bad5
cp -R $D/proj-standard bad6; echo '{"project":[]}' > bad6/.claude/hooks/config.json; chk project-list bad6
cp -R $D/proj-standard bad7; echo '{"project":{"build_cmd":5}}' > bad7/.claude/hooks/config.json; chk project-int bad7
cp -R $D/proj-standard bad8; printf '\xff\xfe\x00bad' > bad8/.claude/hooks/config.json; chk binary-config bad8
cp -R $D/proj-standard bad9; printf '\xff\xfe\x00bad' > bad9/.claude/settings.json; chk binary-settings bad9
cp -R $D/proj-standard "uni é 日本"; chk unicode-path "uni é 日本"
cp -R $D/proj-standard bad10; echo '{not' > bad10/.claude/.claudekit-manifest.json; chk bad-manifest bad10
cp -R $D/proj-standard bad11; : > bad11/.claude/profiles/strict/profile.json; chk empty-profile bad11
echo "--- strict + json exit codes"; $CK doctor $D/proj-standard --json --strict >o.json 2>/dev/null; echo "strict-json rc=$? exit_code=$(python3 -c "import json;d=json.load(open('o.json'));print(d['exit_code'],d['ok'],d['strict'])")"
$CK doctor $D/proj-standard --json --min-score 101 >o.json 2>/dev/null; echo "min101 rc=$? $(python3 -c "import json;d=json.load(open('o.json'));print(d['exit_code'],d['ok'],d['min_score'],d['verdict'])")"
$CK doctor $D/proj-standard --json --min-score -5 >o.json 2>/dev/null; echo "min-5 rc=$?"
