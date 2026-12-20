### Added
- `ck queue mcp`: a read-only stdio MCP server with four tools (`queue_status`, `queue_mine`, `queue_needs_owner`, `queue_pr`) so any Claude session can look up the PR queue. Output is capped at 2 KB and queue text is quoted as data. Registering it with Claude Code is a one-line owner step, see `docs/queue-flow/MCP.md`.
