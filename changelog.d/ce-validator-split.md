### Changed
- Split `claudekit.security.command_validator` into `command_rules`, `git_checks`, `shell_parse`, `heredoc` and the validator class; the import path is unchanged. The fail-open validator gates now load the module together with its sibling modules (and fetch a baseline's siblings by import).
