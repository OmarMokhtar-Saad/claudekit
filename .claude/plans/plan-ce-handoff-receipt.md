# Plan: ce-handoff-receipt — machine-readable session handoff receipt

**Tier**: 2 (new stdlib module + command edits + tests; no security or schema surface elsewhere)

## Goal

Port ChaosEngine's handoff receipt idea: a JSON record (goal, plan path + step, branches/PRs,
pending changes, verify commands) written beside `.claude/session-context.md`, plus a validator.
Nothing equivalent exists: `/save-session` writes prose markdown, `reflection-gate.py` writes a
git-facts-only `session-footprint.md` through `session_digest.py`, reflection receipts are ledger
findings. None is schema-validated or machine-readable for goal, plan step or verify commands.

## Design

- `src/claudekit/handoff_receipt.py` (stdlib only, < 300 lines, no module state): `build`,
  `validate` (returns a list of error strings), `write` (validates, then atomic write of
  `.claude/session-receipt.json`), `read`, `resume_text`, `main` (`write` / `validate` / `show`).
- Receipt is data: verify commands are stored as strings and never executed by the module.
  Plan path must be relative with no `..`. A `schemaVersion` newer than known is rejected.
- Wiring: `.claude/commands/save-session.md` gets a step writing the receipt;
  `.claude/commands/resume-session.md` gets a step validating and showing it.

## Out of scope / follow-ups

`session-start.sh` auto-load and a `reflection-gate.py` auto-write (hook registration is
owner-only); `.claude/skills/context-keeper/SKILL.md` mention (frozen); `ck handoff` verb.

Files:
- src/claudekit/handoff_receipt.py
- tests/test_handoff_receipt.py
- .claude/commands/save-session.md
- .claude/commands/resume-session.md
- CHANGELOG.md
