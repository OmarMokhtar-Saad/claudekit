### Fixed
- Fixed: build-changelog matches section titles case-insensitively and accepts a blank line inside an indented code fence.
- Fixed: build-changelog refuses control characters (NUL and others) in a changelog fragment.
- Fixed: build-changelog exits 2 on a nonexistent or non-directory `--root`.
- Fixed: `build-changelog.py --release` refuses a read-only, symlinked or hard-linked CHANGELOG.md and keeps the file mode.
- Fixed: `ck decide match a b c` takes unquoted words; extra words are refused for other decide actions.
