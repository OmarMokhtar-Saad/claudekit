### Fixed
- The session-start hook now waits up to 8 s (was 2 s) for `git config` and logs a WARN line in hooks.log when it still times out, instead of silently skipping the session title. Prompt-time hooks keep the 2 s limit.
