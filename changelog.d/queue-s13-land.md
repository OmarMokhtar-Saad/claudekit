### Queue
- Auto-land for claudekit, off by default (`dispatch.land`): a green batch whose oracle verdict matches is rechecked and pushed to `main` as the tested sha (`git push origin <sha>:refs/heads/main`, never forced) with the GitHub App identity; any stale check cancels the batch back to `ready`.
- Over-20-minute alerts now say why (`paused`, `red`, `pro_unreachable`, `waiting_for_suite`); repos that cannot land get "green, ready for your merge" and `needs-owner`.
