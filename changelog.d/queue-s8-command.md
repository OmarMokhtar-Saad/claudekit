### Added
- `/queue` command and the `queue-events.py` UserPromptSubmit hook: the owner's typed `/queue approve|drop|pause|resume` is recorded as a grant file (locally on the Air, over ssh from the Pro), and a session sees its new queue events once. `ck queue mine|adopt` and a refusing `ck queue approve|drop|pause|resume` back the command. Off in the `minimal` profile; wired by `scripts/queue-register-hooks.py --hook events`.
- Fixed: `ck queue enqueue` now accepts the `--json -` its ssh transport sends (Pro-to-Air enqueue was rejected with "unrecognized arguments: -").
