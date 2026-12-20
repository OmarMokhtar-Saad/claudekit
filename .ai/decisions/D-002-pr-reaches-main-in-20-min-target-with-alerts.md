---
id: D-002
title: PR reaches main in 20 min: target with alerts
scope: project
status: active
agreed: 2026-12-20
supersedes: []
superseded_by: 
applies: [plan, debug, websearch, edit]
guard_paths: []
guard_keywords: [20 min, merge queue, target, alert, batch]
---

## Rule
A PR should reach main within 20 minutes of READY; a miss raises an alert with the reason (statusline + owner item) and never blocks or cancels work.

## Owner words
> Rule: target + alerts (Recommended)

## Why
Owner 12-20: 20 min is a target, not a guarantee; claudekit only.

## Not allowed
Blocking, cancelling or skipping tests to meet the 20 minutes.

## History
- 2026-12-20 added
