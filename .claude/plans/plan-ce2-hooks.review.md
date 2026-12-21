**APPROVED, score 92.** All the plan's anchors check out against the repo, and there are no CRITICAL or MAJOR findings. I couldn't run anything, so the test red/green checks and the mutant kill claims were checked by reading the code only.

What I checked against the repo:
- **Files list:** it matches the steps. No step writes a file outside the list, and no listed file goes unused.
- **read-dedupe.py:** the anchors are where the plan says (`_safe:35`, `observe:139`, `_classify:182`, `main:224`, the `_safe(...)` line at :234). The hook uses THRESHOLD=2 and EVERY=3, which gives the "read 3 times" vs "read 6 times" numbers that test 6 expects.
- **dod-stop-gate.py:** `_edit_path:80`, `_scan:113-143`, line :154 and IGNORED_PARTS:37 all match. The `seq + 0.5` and `ident=None` rule fits the existing checks at :168 and :172. `.rb` and `.go` are in CODE_EXT.
- **loop-detect.py:** :83 has the advise-once rule the plan describes. The planned cadence (advice on calls 3, 9 and 15, then none) works with the existing tests.
- **Profiles:** `profiles.py:72` and `minimal/profile.json:20` are correct. Adding a line after :20 keeps the JSON valid because :21 still follows.
- **Docs and tests:** the mutants file anchor at :39 is the exact current text, and `.ai/HOOKS.md:66` still has the stale "UNWIRED" wording the plan fixes.
- **Security:** the prune only deletes `read-dedupe-*` files found by listing the state folder, so nothing from the payload becomes a path, and every OS error is ignored. Hashed session ids remove the file-name collision. The gate still blocks with exit 2 and fails open as before.

=== REVIEW ===
SCORE: 92
DECISION: APPROVED
CRITICAL_MAJOR_COUNT: 0
ISSUES:
- [MINOR] Test 6 asserts "`state_rows` shows 2 rows with `reads == 2`", but `state_rows` (tests/read_dedupe_helpers.py:56-59) returns only the `rows` list and cannot give `reads`. — Location: plan Tests, test_read_dedupe_ce2.py #6 — Fix: read `reads` straight from the state JSON, or add a `state_entry` helper to read_dedupe_helpers.py, which is already in Files.
- [MINOR] read-dedupe.py is 245 lines now. Steps 1-3 (hash, prune, signature, guard) push it close to the ~300-line split limit (G-040). — Location: Step 1-3, read-dedupe.py — Fix: keep the additions small; if the file passes 300 lines, stop and report it instead of going over.
- [MINOR] The structure of `shell_written_paths` is not specified. With five write forms in one if/elif walk, it could break the complexity-10 / 50-line limits. — Location: Step 5, dod_cmd.py — Fix: give each write form its own small extractor and pick it through a dict lookup on the command name (`tee`, `sed`, `perl`, `cp`/`mv`/..., `python`/`node`/...), with the redirect handled in the token walk.
- [MINOR] `adv` and `advised` are trimmed separately (`adv` by n_at_last, `advised` by append order). A key dropped from both lists can be advised again as a "first" advice. This is harmless and bounded, but no test covers it. — Location: Step 6 — Fix: mention it in a docstring line or pin it in test_adv_state_is_bounded.
FOLLOW_UPS: I couldn't run the mutant kills (a)-(e) or the red-first failures; the implementer should record them as planned. `panel-format-check.py:53` and `reflection-gate.py:566,733` have the same `stop_hook_active` truthiness bug; the plan already defers them to the coordinator or owner.
=== END REVIEW ===