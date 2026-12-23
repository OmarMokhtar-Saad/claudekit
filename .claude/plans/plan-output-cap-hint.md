# Plan: the output filter stops naming its own override

Tier: 2
Files:
- .claude/hooks/output_filter.py
- .claude/hooks/output-filters.json
- tests/test_output_filter.py
- docs/HOOKS.md
- changelog.d/output-cap-hint.md

## Problem

Every message of the Bash output filter tells the model to prefix the command with
`CK_RAW_OUTPUT=1`. Sessions then put the prefix in front of every command, and the filter
saves nothing. agent-config fixed its copy on 2026-12-23 (PR #101).

## Steps

1. Tests: the shipped summaries, the fallback summary and the inline cap marker carry the
   "Narrow it" hint and never contain `CK_RAW_OUTPUT`. See them fail.
2. Replace the three texts. The hint is one constant in `output_filter.py`; the spill locator
   stays in front of it.
3. Update the module docstring, `docs/HOOKS.md` and the changelog file.

## Not changed

The prefix still disables the filter (`test_raw_output_prefix_disables_the_filter`). The cap
size, the denylist and the spill file stay as they are.
