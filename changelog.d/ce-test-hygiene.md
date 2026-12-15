### Fixed
- `install.sh` reads the source checkout's status with `git --no-optional-locks`, so an interrupted install can no longer leave a stale `.git/index.lock` in the source repo. Assumes git >= 2.15; there is no version guard.
- `security.yml` gives every push its own concurrency slot per commit (as `ci.yml` does), so a push to main no longer replaces another push's pending scan.
- Tests no longer write into the live checkout: the dispatch tests run a copy of the hooks in a sandbox project, the concurrency-guard scratch repo is removed at exit, and the signal test restores SIGINT for its child.
