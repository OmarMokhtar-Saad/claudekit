### Fixed
- `concurrency-guard.py`: plain `git update-ref <branch> <new>` and `git push <remote> --delete`/`:branch` are now denied when they would lose commits held nowhere else (`branch-unpushed-destroy`).
- `concurrency-guard.py`: new `history-erase` rule denies `reflog expire` with an immediate expiry, `gc --prune=now`, `prune` and `filter-branch -f`, which erase the recovery history.
