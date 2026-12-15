### Security
- Fixed: `git restore` is now checked in every command segment, so `git restore --staged x; git restore .` is refused.
- Fixed: a backslash-newline line continuation no longer hides credentials in a git remote URL.
- Fixed: the entropy scan reads stdin as bytes and decodes with replacement, so a non-UTF-8 diff is still scanned; a scan that aborts now prints `entropy-advisory: scan aborted (<ExcType>)` on stdout.
- Fixed: the retry-receipt gate also detects retrying, retried, rerun, "try again", restarted, recreating and unicode-hyphen or zero-width variants, and no longer fires on read-only descriptions such as "review the retry logic".
- Added: `git push origin --delete main`, `-d master` and `:main` refspecs are refused (delete main/master on a remote).
- Tests: `git branch -D -r` remote-tracking deletes are pinned as allowed, the red-proof gate selects blocking hooks by registry tier, and the documented limits of the credential and entropy scans are pinned.
