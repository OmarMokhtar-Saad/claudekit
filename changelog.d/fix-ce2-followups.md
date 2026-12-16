### Fixed
- The installer's hook count now comes from the same counter the docs use (`scripts/gen-docs.py --count-hooks`), so it prints the real hook count instead of every executable including shared libraries; when that script is not reachable it says "hook scripts" and reports the executable count. The wheel now ships `scripts/gen-docs.py` for this.
- `checkpoint-gate` now names the likely cause (no git identity) and the `git config user.name` / `user.email` fix, and quotes git's own error, when it cannot create the restore point.
- The installer's closing NOTE says `ck doctor --strict` warns about each unset build/test/lint command and exits 1 until they are set (and while the optional `jsonschema` package is missing). `--strict` itself is unchanged.
