R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C
BC="/usr/local/bin/python3 $R/r3/p/scripts/build-changelog.py"
export PYTHONDONTWRITEBYTECODE=1 HOME=$R/home3
W=$R/r4/cl-work; rm -rf $W; mkdir -p $W/changelog.d; cd $W
printf '# Changelog\n\n## [Unreleased]\n\n### Fixed\n- Old fix\n\n## [1.0.0]\n\n### Fixed\n- v1 fix\n' > CHANGELOG.md
printf '### Fixed\n- New fix A\n' > changelog.d/aaa.md
printf '### Fixed\n- New fix B\n  continued\n' > changelog.d/bbb.md
printf '### fixed\n- lower case title\n' > changelog.d/ccc.md
printf '### Added\n- Added thing\n  ```\n  ## [Unreleased]\n  ```\n' > changelog.d/ddd.md
echo "--- 1 check"; $BC --root $W --check; echo rc=$?
echo "--- 2 release"; $BC --root $W --release; echo rc=$?; cat CHANGELOG.md; ls changelog.d
echo "--- 3 re-release is a no-op"; $BC --root $W --release; echo rc=$?
echo "--- 4 replay: same fragment re-added after release => SKIP"
printf '### Fixed\n- New fix A\n' > changelog.d/aaa.md; $BC --root $W --release; echo rc=$?; ls changelog.d
echo "--- 5 --released wrong root passes silently"; $BC --root $W/nowhere --released; echo rc=$?
echo "--- 6 --check wrong root"; $BC --root $W/nowhere --check; echo rc=$?
echo "--- 7 CHANGELOG without trailing newline / no Unreleased"
printf '# Changelog\n\n## [1.0.0]\n- x' > CHANGELOG.md; printf '### Fixed\n- z\n' > changelog.d/eee.md
$BC --root $W --release; echo rc=$?; ls changelog.d; cat CHANGELOG.md | head -3
echo "--- 8 fenced code with blank line in body"
printf '### Added\n- thing\n  ```\n  a\n\n  b\n  ```\n' > changelog.d/fff.md; $BC --root $W --check; echo rc=$?
echo "--- 9 title with trailing #/markdown, 2-space-indented heading"
printf '### Added\n- thing\n  ## not a heading\n' > changelog.d/ggg.md; $BC --root $W --check 2>&1 | head -3
