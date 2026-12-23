---
id: D-001
title: claudekit auto-lands green batches
scope: project
status: superseded
agreed: 2026-12-20
supersedes: []
superseded_by: D-004
applies: [plan, debug, websearch, edit]
guard_paths: []
guard_keywords: [merge, main, merge queue, batch, auto-merge, land]
---

## Rule
In claudekit, a PR lands on main automatically when its batch full suite is green on the exact commit; no owner tap.

## Owner words
> Auto for claudekit only (Recommended)

## Why
Owner 12-20: trial the automatic PR flow on claudekit only; other repos keep the owner's tap (G-001/G-004).

## Not allowed
Landing without a green full suite on the exact commit; auto-landing in any other repo.

## History
- 2026-12-20 added
- 2026-12-23 superseded by D-004: Owner chose flaky-test quarantine (2026-12-23); capped list file approach.
