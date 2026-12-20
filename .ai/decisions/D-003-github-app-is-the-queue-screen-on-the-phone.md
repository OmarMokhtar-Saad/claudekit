---
id: D-003
title: GitHub app is the queue screen on the phone
scope: project
status: active
agreed: 2026-12-20
supersedes: []
superseded_by: 
applies: [plan, edit]
guard_paths: []
guard_keywords: [github app, mobile, phone, status, label, comment, /queue]
---

## Rule
On the phone, the GitHub app is the queue screen: each queued PR gets a ck-queue commit status, a needs-owner label when it waits for the owner, and one bot comment edited in place per batch; the owner may steer with /queue retry|drop|pause comments from allow-listed GitHub logins. The Claude app stays for session work.

## Owner words
> yes (to: GitHub app as queue screen: status, label, one comment, /queue comment commands)

## Why
Owner 12-20: the phone needs a queue view without a new app; professional merge queues (Mergify, bors, Kodiak) use the PR page as the control surface.

## Not allowed
A new phone app or chat bot; more than one bot comment per PR; acting on /queue comments from logins not in the local allow-list.

## History
- 2026-12-20 added
