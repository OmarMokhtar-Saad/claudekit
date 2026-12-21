#!/bin/bash
# replay C1, C2 from the fresh copy r4
. /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/env4.sh
cd /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/r4
python3 -c "import claudekit;print(claudekit.__file__)"
echo "--- C1 NUL byte in fragment"
git status --short | head -1
rm -f changelog.d/nul.md
printf '### Added\n- nul\x00x\n' > changelog.d/nul.md
python3 scripts/build-changelog.py --check; echo "rc=$?"
rm -f changelog.d/nul.md
echo "--- C2 nonexistent --root"
python3 scripts/build-changelog.py --check --root /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/does-not-exist; echo "check rc=$?"
python3 scripts/build-changelog.py --release --root /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/does-not-exist; echo "release rc=$?"
python3 scripts/build-changelog.py --released --root /private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E/does-not-exist; echo "released rc=$?"
git status --short | head -3
