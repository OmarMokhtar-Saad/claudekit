---
id: D-004
title: claudekit auto-lands green batches (quarantine-aware)
scope: project
status: active
agreed: 2026-12-23
supersedes: [D-001]
superseded_by: 
applies: [plan, debug, websearch, edit]
guard_paths: []
guard_keywords: []
---

## Rule
In claudekit, a PR lands on main automatically when its batch full suite is green on the exact commit, not counting failures of tests on the owner's quarantine list; no owner tap. The list is a file only the owner edits, at most 5 tests, each with a reason and an expiry of up to 14 days; a list that breaks these limits is ignored whole. Quarantined failures are still recorded and shown.

## Owner words
> Change D-001 (Recommended)

## Why


## Not allowed
Landing when any test not on the quarantine list fails or the suite did not finish; auto-landing in any other repo; agents editing the quarantine list.

## History
- 2026-12-23 added (supersedes D-001)
