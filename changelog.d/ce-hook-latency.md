### CI
- CI now fails when the median of `dispatch.sh PreToolUse` on a noop payload (7 runs, 2 warm-ups) exceeds 1500 ms (about 290 ms measured locally); override with `CK_HOOK_LATENCY_CEILING_MS`.
