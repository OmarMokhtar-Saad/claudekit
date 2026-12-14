# Plan: ce-conflict-scan (port ChaosEngine instruction-conflict scan into `ck doctor`)

Tier: 3 (touches `src/claudekit/cli/main.py`, doctor)

Files: src/claudekit/instruction_conflicts.py, src/claudekit/instruction_conflicts.json, src/claudekit/cli/main.py, pyproject.toml, tests/test_instruction_conflicts.py, CHANGELOG.md, .claude/plans/plan-ce-conflict-scan.md

## Prior art
No equivalent in claudekit (grep of doctor, hooks, `.ai/`, CHANGELOG for "instruction conflict": none). Source: ChaosEngine `harness/references/instruction-conflicts.json` + `runtime/instruction_mode.py:conflicts`.

## Design
- JSON rules (id, regex, rule, fix) rewritten for claudekit gates: --no-verify/hooks bypass, force push, commit to main/no PR, skip review/plan/verify, "just commit", skip tests.
- Stdlib scanner: reads CLAUDE.md, AGENTS.md, .claude/CLAUDE.md, skills/*/SKILL.md, agents/*.md. Skips fenced code and lines that are themselves prohibitions (never/do not/must not/require/detect...), so gate text does not flag itself.
- Doctor: one `check()` after the install-version block; "warn" when hits exist (never fails), pass when none.
- pyproject package-data ships the JSON.

## Steps
1. Add scanner + JSON. 2. Wire doctor check. 3. Behavioral tests (planted line flagged; prohibition/fence not; doctor output; repo corpus limited to known hits). 4. CHANGELOG.

## Known hits in frozen files (reported, not fixed)
git-workflow/SKILL.md:195, prompt-injection-defense/SKILL.md:55, agents/coordinator.md:296 - all prose about the gate.
