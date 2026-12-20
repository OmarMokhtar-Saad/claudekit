# Queue line for your statusline

`ck queue line` prints one line of PR-queue state, at most 120 characters, or nothing at all when nothing needs
your attention and nothing is running. It only reads local queue files: it never writes, never creates a
directory and never uses the network.

## What the line shows

Segments appear in this order, joined by ` · `:

| Segment | Example | When |
| --- | --- | --- |
| running PR | `claudekit #12 testing b-0001·ETA 9m` | the best entry that is testing, bisecting or ready (testing and bisecting first, then ready; ETA only when known) |
| needs you | `1 needs you` | entries labelled `needs-owner` (open or failed; never merged, cancelled or removed) |
| over 20 minutes | `2 over 20m` | open entries that passed the 20-minute target |
| unreadable | `queue unreadable` | a queue file is corrupt or has an unknown version |
| Pro unreachable | `Pro unreachable` | the last Pro check is older than 180 seconds |
| stale copy | `(Air copy 5m old)` | on the Pro, the Air copy is older than 180 seconds |

A full line looks like:

```
claudekit #12 testing b-0001·ETA 9m · 1 needs you · Pro unreachable · (Air copy 5m old)
```

Rules worth knowing:

- Queued PRs alone print nothing: a queued PR waits on no action from you and nothing runs for it. The board
  lists queued entries.
- "Pro unreachable" and "(Air copy ...)" only show while at least one PR is open (queued, ready, testing or
  bisecting). With nothing open, nothing waits on the Pro, so these warnings stay quiet. If no check time is
  recorded yet, there is no segment.
- `needs you` also counts failed entries that wait for you, so the number can be larger than the number of open
  PRs (a queue with only one failed, `needs-owner` entry prints exactly `1 needs you`).
- Counts show as `99+` beyond 99, and the copy age as `999m+` beyond 999 minutes.
- When the line is too long, the running-PR part is shortened with `…`; the warnings are never cut.
- Roles: `air` reads its own state directory, `pro` reads the mirror, as set in `~/.claude/queue/config.json`.
  With no config file the default is role `air`, reading `~/.claude/queue/state`.

## Install

```
mkdir -p ~/.claude/queue && cp templates/statusline/queue-line.sh ~/.claude/queue/queue-line.sh
```

The template is in a claudekit clone (or the installed package source) at `templates/statusline/queue-line.sh`.
Set `CK_BIN` to use a `ck` that is not on your `PATH`; extra arguments (`--repo`, `--root`, `--config`) are passed
on. The script always exits 0 and prints nothing on any error, so it cannot break your statusline.

Add two lines to your own statusline script:

```
q="$(sh "$HOME/.claude/queue/queue-line.sh")"
[ -z "$q" ] || printf ' | %s' "$q"
```

Then have Claude Code refresh the statusline every 30 seconds (owner edit: settings are owner-only; this repo never
changes your settings.json):

```
"statusLine": {"type": "command", "command": "<your script>", "refreshInterval": 30}
```

## Rollback

Delete the two lines from your statusline script (and the copied `queue-line.sh` if you like).
