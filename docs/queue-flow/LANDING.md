# Queue flow: landing check (gate G2)

S13 lands green batches on `main` by pushing the tested sha directly. This page records the check that
GitHub accepts that push from the queue bot and refuses it from everyone else.

## The bot

- GitHub App `ck-queue-omar` (app id 6315267), private, no webhook. Permissions: contents write,
  statuses write, pull requests write, issues write, checks read, metadata read.
- Installed on all of the owner's repos (installation 195332417). It may land only where an owner rule
  allows it; today that is claudekit alone (D-001). Every other repo gets "green, ready for your merge".
- Credentials (app id, private key) live in `~/.config/ck-queue/app.json` (mode 600) on the Pro. The
  machine that runs landing needs its own copy before S13.

## claudekit `main` rule

Ruleset 29496345 "main: require ci-ok": required checks `ci-ok` and `security-scan` from GitHub
Actions. The app is the only bypass actor (`always`), added 2026-12-20. Queue batch branches do not run
GitHub Actions, so a batch sha never has those checks: landing needs the bypass.

## Check run 2026-12-20

On a temporary branch `queue-g2-landing-test` with a temporary ruleset (required `ci-ok` from Actions,
non-fast-forward blocked, app as bypass), starting at `main` 9328f2f:

| Step | Actor | Result |
|---|---|---|
| Move the branch to a new commit (required check missing) | owner login | refused (HTTP 422) |
| Post status `ci-ok=success` on the commit | bot | accepted (a bot status does not satisfy an Actions-pinned check) |
| `git push <sha>:refs/heads/<branch>` (fast-forward) | bot | accepted through the bypass |
| `git push --force` back to the old sha | bot | **accepted**: the bypass also skips the non-fast-forward rule |

The temporary ruleset and branch were deleted afterwards.

## What follows for S13

- The bypass covers every rule in the ruleset, force push included. The only guard against a bot
  force push is S13's own code: the push is exactly `git push origin <sha>:refs/heads/main`, never
  `--force` (S13 verify).
- Required before `land` is 1 (owner decision 12-21): a second ruleset on `main` with only "block force pushes" and no
  bypass actors. GitHub would then refuse a force push to `main` from anyone, the bot included.
- Your own login (and every Claude session using it) still cannot move `main` without green Actions
  checks, so G-001 and G-004 stay enforced by GitHub outside the queue.

## S13 behaviour

- Gates, in order: the repo is in `LAND_REPOS` (claudekit) and `dispatch.land` is 1; the queue is not
  paused; the oldest `would_land` batch has an oracle journal entry in state `match` with verdict `ok`;
  then a recheck right before the push: members still open, heads and gated labels unchanged, trunk still
  the batch base, the `queue/batch-<id>` tip equal to the tested sha, and the sha a fast-forward of trunk.
  Any failure cancels the batch (members back to `ready`, note `land_stale:<reason>`); only `paused`
  leaves it untouched.
- The push is exactly `git push origin <sha>:refs/heads/main`: no `-c`, no flag, no `+`. The App token
  reaches git only through the environment (`PUSH_AUTH`: credential helper or extraheader).
- Identity: the GitHub App from INSTALL A6, which is the ruleset bypass actor. The PAT cannot push `main`.
- A landing is appended as one JSON line (`at, repo, batch, sha, prs`, no token) to `<audit_root>/land.log`.
  A refused or failed landing leaves no line there: look for the report notes `land_stale:<reason>`,
  `land_push_failed`, `land_token:<reason>` or `land_paused`.

## Force-push ruleset (required before landing)

The bypass also skips the non-fast-forward rule, so without a server guard a force push is blocked only by
code (the exact argv above), and a future code bug could force-push. So the server guard is a prerequisite: a second ruleset on `main` with only "block force pushes" and no bypass actors
  (INSTALL A6 step 4). GitHub then refuses force pushes from anyone, the bot included, at the cost of one
  more ruleset to maintain; a deliberate history rewrite would need the ruleset disabled first.
