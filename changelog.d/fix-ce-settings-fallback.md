### Fixed
- Hooks: the post-edit-diagnostics hook now finds the project root when `CLAUDE_PROJECT_DIR` is unset (git top level, then the working directory), like the other hooks.
