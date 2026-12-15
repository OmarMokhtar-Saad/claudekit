### Fixed
- `review-risk.py` reads the range with `-z`: non-ASCII paths are no longer git-quoted and a rename scores both the old and the new path. A bare `Files:` line followed by a bullet list is read; an empty list exits 2 instead of rating `low`. A malformed state entry is ignored instead of crashing, and the state file lives at the repo root when `CLAUDE_PROJECT_DIR` is unset.
- `fleet-sync.py` skips a project file that is not valid UTF-8, survives one failing project (it is reported as ABORTED and the run exits 1 after writing the report), and validates `fleet-private.json` with a warning instead of crashing on import.
- The instruction-conflict scan now flags IC-06 ("do not run the tests"), scans `.claude/commands/*.md` and reads non-UTF-8 files with replacement characters.
- `project-map.py` no longer maps untracked `node_modules/`, `venv/` and similar directories in a git repo.
