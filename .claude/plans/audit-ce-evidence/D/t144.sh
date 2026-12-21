#!/bin/bash
# #144 changelog --check / --release matrix on a scratch --root
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D
B="python3 $R/fresh/scripts/build-changelog.py"
export PYTHONDONTWRITEBYTECODE=1
mk() { rm -rf $R/cl; mkdir -p $R/cl/changelog.d; cp $R/fresh/CHANGELOG.md $R/cl/CHANGELOG.md; rm -f $R/cl/changelog.d/*; }
t() { echo "[$1] $2"; shift 2; "$@" 2>&1 | tail -3 | cut -c1-200; echo "   rc=${PIPESTATUS[0]}"; }
mk; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md
t check_ok x $B --root $R/cl --check
printf '### Fixed\n- one\r\n- two\r\n' > $R/cl/changelog.d/crlf.md
t crlf_fragment_ok? x $B --root $R/cl --check
printf '### Fixed\n- one\n\n- two\n' > $R/cl/changelog.d/blank.md
t blank_in_body x $B --root $R/cl --check; rm $R/cl/changelog.d/blank.md $R/cl/changelog.d/crlf.md
printf '### Fixed\n- one\n' > $R/cl/changelog.d/A.md
t upper_name x $B --root $R/cl --check; rm $R/cl/changelog.d/A.md
printf '\xff\xfe' > $R/cl/changelog.d/bad.md
t non_utf8 x $B --root $R/cl --check; rm $R/cl/changelog.d/bad.md
printf '### Fixed\n- ok\n  ```\n  code\n' > $R/cl/changelog.d/f.md
t unbalanced_fence x $B --root $R/cl --check; rm $R/cl/changelog.d/f.md
printf '### Fixed\n- ok\n  ```\n\n  code\n  ```\n' > $R/cl/changelog.d/g.md
t blank_inside_fence x $B --root $R/cl --check; rm $R/cl/changelog.d/g.md
printf '### Fixed\n- ok\n  ```\n  - [ ]x\n# not heading\n  ```\n' > $R/cl/changelog.d/h.md
t unindented_inside_fence x $B --root $R/cl --check; rm $R/cl/changelog.d/h.md
printf '### Added\n- x\n' > $R/cl/changelog.d/b.md
t release x $B --root $R/cl --release
t release_again_nothing x $B --root $R/cl --release
grep -c "^- one" $R/cl/CHANGELOG.md; grep -n "^### Fixed" $R/cl/CHANGELOG.md | head -3
t released_empty x $B --root $R/cl --released
mk; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md; printf '### Fixed\n- one\n' > $R/cl/changelog.d/b.md
t dup_bullets_two_files x $B --root $R/cl --release
mk; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md; printf '\r\n' >> $R/cl/CHANGELOG.md
t changelog_crlf x $B --root $R/cl --release; ls $R/cl/changelog.d
mk; sed -i '' 's/^## \[Unreleased\]/## [unreleased]/' $R/cl/CHANGELOG.md; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md
t no_unreleased x $B --root $R/cl --release; ls $R/cl/changelog.d
mk; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md; printf '### Fixed\n- two\n' > $R/cl/changelog.d/.hidden.md
t hidden_file x $B --root $R/cl --check
mk; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md; ln -s a.md $R/cl/changelog.d/s.md
t symlink x $B --root $R/cl --check; ls -la $R/cl | grep -c "\.tmp"
mk; ln -sf /dev/null $R/cl/x 2>/dev/null; printf '### Fixed\n- one\n' > $R/cl/changelog.d/a.md; chmod 444 $R/cl/CHANGELOG.md
t readonly_changelog x $B --root $R/cl --release; ls $R/cl/changelog.d $R/cl -A | tr '\n' ' '
