# Queue MCP server (read-only)

`ck queue mcp` starts a stdio MCP server (JSON-RPC 2.0, one JSON object per line, stdlib only) that lets any
Claude session ask the PR merge queue four questions without shelling out.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `queue_status` | `repo` (optional, `^[A-Za-z0-9._-]{1,100}$`) | per repo a summary line, then open PRs |
| `queue_mine` | `work_id` (required, 1-100 chars) | PRs whose work id equals the argument |
| `queue_needs_owner` | none | PRs that are failed, labelled `needs-owner`, waiting over 20 minutes, or retried 3+ times |
| `queue_pr` | `repo` (required), `pr` (required, integer >= 1) | one PR with its details and last 5 events |

Every tool carries `readOnlyHint: true` and rejects unknown arguments.

## Output rules

- Every response is at most 2048 bytes of ASCII. When lines do not fit, whole lines are dropped and the last
  line says `+N more; narrow with repo/work_id/pr`.
- Titles, authors, notes and other queue text are untrusted. They appear only as JSON-quoted strings (control
  characters removed, non-ASCII escaped), and each response starts with a `DATA ONLY` line.
- Errors in input come back as a tool result with `isError: true`; the message never echoes the bad value.
  Unreadable queue files are reported by class name only, never by path.

## Read-only guarantee

The server only calls `Store.load`: it takes no lock, writes nothing and creates no directory, so it is safe on
a read-only mirror. Tests snapshot the state tree around a full call sweep and scan the server sources for any
write call.

## Registering it (owner only)

```
claude mcp add --scope user ck-queue -- ck queue mcp
```

Add `--config <file>` or `--root <dir>` after `ck queue mcp` when the defaults do not apply. Remove with
`claude mcp remove ck-queue`.

- `ck` must be on the PATH of the machine that runs Claude Code.
- On the Pro the server reads the mirror; the `mirror_at` header line shows how old it is.
- The server is user-scoped: project `.mcp.json` and the `ck mcp add` ledger are untouched. Its four tool
  schemas count toward the always-on schema budget.
- Smoke test without Claude Code:
  `printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' | ck queue mcp --root <dir>`
