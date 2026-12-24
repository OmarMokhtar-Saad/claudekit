### Fixed
- Queue notes are now accurate: a red caused only by `checks:` ids says "checks red, suite skipped" instead of "suite red", and a green batch says "would land" without "(dry)".
- `ck ship` now retries an ssh enqueue once, after 2 s, when it times out or the connection fails (exit 124/255).
- The queue no longer reruns a failed test as flaky when the batch changed or deleted a `conftest.py` above it.
- `ck --version` now appends the short commit sha (from the source checkout or the installer's `direct_url.json`), so two installs of one version can be told apart.
- `ck receipt --scope none` now passes only for a non-empty diff that touches nothing outside `docs/`, `changelog.d/`, `README.md` and `CHANGELOG.md`.
- `ck queue status` shows `would_land` for members of a batch about to land (JSON adds `would_land: true`), and a re-enqueue now updates the PR title.
