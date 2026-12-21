#!/bin/bash
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env.sh
S=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/src/scripts/build-changelog.py
T=$(mktemp -d /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/clm.XXXX)
mk(){ chmod -R u+w $T/r 2>/dev/null; rm -rf $T/r; mkdir -p $T/r/changelog.d; printf '# Changelog\n\n## [Unreleased]\n\n### Added\n- old\n\n## [1.0.0]\n- x\n' > $T/r/CHANGELOG.md; }
run(){ echo "--- $1"; shift; python3 $S --root $T/r "$@"; echo "rc=$?"; }
mk; printf '### Added\n- ok\n' > $T/r/changelog.d/a.md; printf '\xef\xbb\xbf### Added\n- bom\n' > $T/r/changelog.d/bom.md; run bom --check
mk; printf '### Added\n- nul\x00x\n' > $T/r/changelog.d/nul.md; run nul --check
mk; printf '### Added\n- tab\n\t- sub\n' > $T/r/changelog.d/tab.md; run tab --check
mk; printf '### Added\n- x\n' > "$T/r/changelog.d/ünï.md"; run unicode-name --check
mk; printf '### Added\n- a\n' > $T/r/changelog.d/.gitkeep; run gitkeep --check; run gitkeep-released --released
mk; printf '### Added\n- a\n' > $T/r/changelog.d/A.md; run uppercase --check
mk; mkdir $T/r/changelog.d/sub; run subdir --check
mk; printf '### Added\n- a\n' > $T/r/changelog.d/real.md; ln -s real.md $T/r/changelog.d/link.md; run symlink --check
mk; printf '### Added\n- a\n' > $T/r/changelog.d/a.md; run release-once --release; cat $T/r/CHANGELOG.md; ls -A $T/r/changelog.d; run release-twice --release
mk; printf '### Added\n- a\n' > $T/r/changelog.d/a.md; printf '### Fixed\n- b\n' > $T/r/changelog.d/b.md; chmod 444 $T/r/CHANGELOG.md; chmod 555 $T/r; run readonly-dir --release; ls -A $T/r/changelog.d $T/r; chmod 755 $T/r
mk; python3 -c "open('$T/r/changelog.d/big.md','w').write('### Added\n'+'- line\n'*400000)"
time run huge --check
mk; printf '### Added\n- a\n' > $T/r/changelog.d/a.md; printf '```\n## [Unreleased]\n```\n' > $T/r/CHANGELOG.md;  run fenced-only --release
mk; printf '### Added\n- a\n' > $T/r/changelog.d/a.md; run no-changelog-file-but-missing-root --release --root /nonexistent
echo $T
