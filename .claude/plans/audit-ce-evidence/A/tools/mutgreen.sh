#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A
M=$R/tools/mutrun.sh
H=.claude/hooks
DOD="tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py"
RD="tests/test_read_dedupe.py tests/test_read_dedupe_mutants.py"
MB="tests/test_memory_budget_hook.py tests/test_memory_budget_followups.py"
' '' tests/test_profiles.py tests/test_profiles_python_guards.py
' '' tests/test_profiles.py tests/test_profiles_python_guards.py
bash $M D2 $H/dod-stop-gate.py 'AGENT_TOOLS = ("Agent", "Task")' 'AGENT_TOOLS = ("Agent",)' $DOD
bash $M D3 $H/dod-stop-gate.py 'VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")' 'VERIFIER_AGENTS = ("verifier", "reviewer")' $DOD
bash $M D5 $H/dod-stop-gate.py '        lines = lines[1:]' '        pass' $DOD
bash $M D11 $H/dod-stop-gate.py 'r"(^|[\s;&|(])(ruff\s+check|mypy|shellcheck|tsc|eslint)\b"' 'r"(^|[\s;&|(])(ruff\s+check|mypy|shellcheck|tsc)\b"' $DOD
bash $M MB2 $H/memory-budget.py 'if lines * 100 >= INDEX_CUT_LINES * pct or' 'if lines * 100 > INDEX_CUT_LINES * pct or' $MB
bash $M MB3 $H/memory-budget.py 'state = dict(list(state.items())[-KEEP_SESSIONS:])' 'state = dict(state)' $MB
bash $M MB4 $H/memory-budget.py '(lines > prev[0] or size > prev[1])' '(lines > prev[0])' $MB
bash $M MB6 $H/memory-budget.py 'return os.stat(path).st_uid == os.getuid()' 'return True' $MB
bash $M LD5 $H/loop-detect.py 'sort_keys=True' 'sort_keys=False' tests/test_loop_detect.py
bash $M BC3 $H/brief-contract-gate.py 'CAP_RE = re.compile(r"(?i)\bat most \d+ words\b|scratchpad")' 'CAP_RE = re.compile(r"(?i)\bat most \d+ words\b")' tests/test_brief_contract_gate.py
bash $M BC5 $H/brief-contract-gate.py 'GATED = {"Agent", "Task"}' 'GATED = {"Agent"}' tests/test_brief_contract_gate.py
