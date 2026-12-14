### Changelog files
- Added: a pull request now adds `changelog.d/<name>.md` instead of editing `CHANGELOG.md`, so open pull requests no
  longer conflict on it. `python3 scripts/build-changelog.py --check` runs in CI, `--release` moves the files into
  `CHANGELOG.md`, and a tag build fails while any file is left.
