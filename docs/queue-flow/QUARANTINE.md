# Flaky-test quarantine

A short list of named tests that the merge queue does not block on while they are being fixed. Only the owner
edits it. A real bug inside a listed test is also waived until the entry expires, so keep the list small.

## When to flag a test

Flag a test only with this evidence: it **fails under load and passes alone on the same sha**.

Then add an entry to the list file and fix the test before the entry expires.

## The list file

The path is fixed: `~/.claude/queue/quarantine.json`, on the dispatcher machine (the Air). `--config` does not
move it, and it is never kept in a repo or in the queue's state folder.

```json
{"version": 1, "repos": {"claudekit": [
  {"test": "tests/queue_flow/test_grant_recv.py::test_name",
   "reason": "subprocess timeout under load", "added": "2026-12-23", "expires": "2027-01-06"}]}}
```

- `test`: one exact test id. It starts with `tests/`, contains `::`, has no spaces and appears once.
  Whole files, check ids, prefixes and globs do not work.
- `reason`: 1 to 200 printable ASCII characters.
- `added`, `expires`: dates. An entry is active from `added` to `expires`, both included (UTC).
- The file must be a regular file (not a symlink), owned by you, not writable by group or others, and at
  most 64 KiB.

## Caps

- At most 5 entries per repo. Expired entries count too, so remove them.
- `expires` is at most 14 days after `added`, and never before it.

Raising a cap needs a pull request that the owner approves. The policy files (`quarantine.py`,
`quarantine_pro.py`, `quarantine_journal.py`, `runner_report.py`, `runner_retry.py` and
`eligibility.py` under `src/claudekit/queue/`) are protected: a pull request that touches one never lands by itself.

## If the file is wrong

One invalid entry, bad JSON, an unknown version, too many entries or an unsafe file makes the queue ignore
the whole list for that repo and print an error code. Nothing is waived then.

## What is never waived

A failure is waived only when every failure in the test run is accounted for by a named test. Nothing is
waived when:

- the run timed out, was cancelled, was lost, was suspended or hit an infrastructure fault;
- pytest reported errors (a fixture error, for example), or a test worker crashed;
- the session was stopped early: a `stopping after` line, or any pytest `!!!! ... !!!!` banner, such as one
  from `pytest.exit` or a custom stop;
- the list of failed tests may be cut off;
- the runner on the Pro is an old version that does not report whether failures are accounted for.

If listed and unlisted tests fail together, the run stays red and only the unlisted tests are rerun and
blamed.

The runner's one retry of failed tests (see [INSTALL.md](INSTALL.md)) does not change this: if a
quarantined test still fails on the retry, the run stays red with its first failure list and the
waiver applies as above.

**GitHub CI is not covered.** Landing also needs CI to pass, so the same flake on the pull request's CI still
holds the batch.

## Seeing what happened

```bash
ck queue quarantine [--repo <repo>] [--config <path> | --root <state-dir>]
```

It is read only: it shows each entry (active or expired, reason, expiry), any load error and the last 10
waivers. There is no add or remove command on purpose. Run it on the dispatcher machine; on the Pro it only
tells you that the list lives there.

- Every change to the list that the dispatcher acts on is recorded and printed on its next tick. Waivers
  are recorded in `quarantine.log` in the state folder. If a record cannot be written, nothing is waived.
- When a batch passes because of a waiver, `ck queue show <pr>` usually carries the note
  `waived (quarantine list)`. A release through the bisect flaky path or an oracle proof shows the waiver
  only in `ck queue quarantine` and the journal.

## Agents and the file

A hook denies agent writes to `quarantine.json` and `quarantine.log`. It is a speed bump, not a sandbox: any
process running as your user can still write the file, and a copy into the folder that does not name the
file is not caught. The record printed on the next tick is how you notice a change.

## Rollout

1. Merge the change.
2. Update `ck` on the Pro runner first, then on the Air. The hook must be installed on the Air before the
   file exists.
3. The owner creates the file.

## Rollback

- Right away: delete or rename `quarantine.json`. From the next tick the queue behaves as before.
- Fully: revert the pull request. Old readers ignore the extra result fields.
