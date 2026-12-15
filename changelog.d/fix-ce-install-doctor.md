### Fixed
- Install: the target project's .gitignore now also ignores .claude/state/, .claude/hooks/.state/, .claude/runtime/,
  .claude/project-map.md, .claude/project-map.cache.json, .claude/session-receipt.json and a global __pycache__/
  entry (it matches __pycache__ directories anywhere in the project, not only under .claude/).
- Doctor: a wrong-typed or non-UTF-8 settings.json or hooks/config.json is reported as a failing check, not a traceback.
- Doctor: the three config.json "not configured" warnings now appear in `--json` checks[] with a fix_next.
- Doctor: fix_next for a broken config.json, profile.json or settings.json names a command that repairs it, not `ck update`.
- Plans: .claude/plans/INDEX.md is no longer tracked (it is generated and gitignored).
