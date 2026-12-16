### Fixed
- read-dedupe: session ids that differ only in punctuation or length no longer share a state file, state files older than 14 days are pruned, a file changed on disk since its last Read resets its repeat count, and `ECC_HOOK_PROFILE=minimal` now silences it (it is declared in the `minimal` profile).
- dod-stop-gate: `sed -i`, redirects, heredoc-fed `cat >`, `tee`, `cp`/`mv` and inline-script writes to named code files count as edits; a `stop_hook_active` of `"false"` or `"0"` no longer counts as active.
- loop-detect: a persisting identical-call loop is advised again every 6 calls (at most 3 advices per call).
- docs: `.ai/HOOKS.md` no longer calls the retry-receipt gate unwired.
