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
- Optional hardening (owner's call): a second ruleset on `main` with only "block force pushes" and no
  bypass actors. GitHub would then refuse a force push to `main` from anyone, the bot included.
- Your own login (and every Claude session using it) still cannot move `main` without green Actions
  checks, so G-001 and G-004 stay enforced by GitHub outside the queue.
