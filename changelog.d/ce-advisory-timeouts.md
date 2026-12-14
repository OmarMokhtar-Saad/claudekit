### Changed
- Every PostToolUse hook in `.claude/settings.json` now has an explicit timeout (5-10 s), so a hung advisory hook cannot stall a tool call. Reaches installs through the settings template.

### Added
- `read-dedupe.py` is wired as a PostToolUse trial (matcher `Read|Edit|Write|MultiEdit|NotebookEdit`, timeout 5 s).
