# Rejection brief — `ce-entropy-stopwords`

Append-only; one section per non-approving review round. The session id is a local transcript filename (`transcript-miner.py <session-id> --around ce-entropy-stopwords`), never a credential. Absolute paths and session tokens never appear here.

<!-- round: 2 -->
## Round 2 — REVISE (88)

- recorded: 2026-12-14T16:54:59Z
- session: unknown
- prompt_version: f806bb4a
- trail: 84/REVISE -> 88/REVISE
- defect_type / trigger: (unclassified — assigned by /flow-retro or a human; a guessed classification is worse than an absent one)

### Findings
- [MAJOR] Mutant (b) patches `entropy._STOPWORDS`, but `_has_stopword` reads the precomputed `_SHORT_STOPWORDS` and `_LONG_STOPWORDS`, so the patch has no effect and the mutant test fails on a correct implement
- [MINOR] The short-word-inside-random-key test value should assert that it contains no long stopword.
- [MINOR] Step 4 MIT table column fix is not visible in the delta, so it could not be confirmed.

### 5-whys (a writing template, not a clustering method)
1. Why was this rejected? 
2. Why? 
3. Why? 
4. Why? 
5. Root cause: 

