#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env4.sh
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E
rm -rf $R/c1root; mkdir -p $R/c1root/changelog.d
cp $R/r4/CHANGELOG.md $R/c1root/
printf '### Added\n- nul\x00x\n' > $R/c1root/changelog.d/nul.md
python3 $R/r4/scripts/build-changelog.py --release --root $R/c1root; echo "rc=$?"
grep -c $'\x00' $R/c1root/CHANGELOG.md
python3 -I -c "print(open('$R/c1root/CHANGELOG.md','rb').read().count(b'\x00'),'NUL bytes in CHANGELOG.md')"
