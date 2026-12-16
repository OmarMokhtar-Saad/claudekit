### Changed
- Tests: the hook latency gate now also times Bash and Edit PreToolUse payloads, each against 3x its idle-machine baseline, so a slow per-tool handler fails CI (A-F14).
