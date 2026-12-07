# Rejection brief — `security-guard-hardening`

Append-only; one section per non-approving review round. The session id is a local transcript filename (`transcript-miner.py <session-id> --around security-guard-hardening`), never a credential. Absolute paths and session tokens never appear here.

<!-- round: 2 -->
## Round 2 — REVISE (86)

- recorded: 2026-12-07T20:01:07Z
- session: 09db359e-bb25-5206-9059-bcab5d67f0b8
- prompt_version: 2b63721
- trail: 85/REVISE -> 86/REVISE
- defect_type / trigger: (unclassified — assigned by /flow-retro or a human; a guessed classification is worse than an absent one)

### Findings
- [MAJOR] The backtracking test cannot fail for the new git rows. It is the plan's only stated mitigation for catastrophic backtracking (Risk assessment). The inputs `"git " + "a " * 50000` and `"find " + "x" *
- [MINOR] The end-to-end test says to copy the payload shape from `tests/test_security_hooks.py`. That file has no `command-guard`, `subprocess` or `ECC_HOOK_PROFILE` references (grep returned none). The file t
- digest-978e86be7768c8ce
- [MINOR] The lowercase-everything change makes `extra_protected` and every existing pattern case-insensitive. The plan states this and relies on `tests/test_security.py` to catch a flip. It also says any pinni

### 5-whys (a writing template, not a clustering method)
1. Why was this rejected? 
2. Why? 
3. Why? 
4. Why? 
5. Root cause: 

