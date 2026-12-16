### Fixed
- `review-risk.py classify` no longer counts added lines of docs files (`*.md`, `docs/`, `.ai/`, `.claude/plans/`) for the keywords signal. An edited agent prompt (`.claude/agents/*.md`) that only mentions words like `allowedTools` now scores medium, not high.
- `flake_triage.py` kills the whole process group when a run times out or when it receives SIGTERM/SIGHUP, so test grandchildren no longer outlive it. A caller that ignores SIGHUP keeps that behaviour. A run whose runner leaves a background process holding the pipe stays `unmeasured`.
- `failure-classify.py` reads only the tail of a large log instead of loading the whole file.
