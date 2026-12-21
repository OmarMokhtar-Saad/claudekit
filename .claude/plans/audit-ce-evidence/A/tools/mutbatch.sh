#!/bin/bash
R=/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A
M=$R/tools/mutrun.sh
H=.claude/hooks
DOD="tests/test_dod_stop_gate.py tests/test_dod_stop_gate_mutants.py"
RD="tests/test_read_dedupe.py tests/test_read_dedupe_mutants.py"
MB="tests/test_memory_budget_hook.py tests/test_memory_budget_followups.py"
bash $M D1 $H/dod-stop-gate.py 'IGNORED_PARTS = ("/.claude/plans/", "/changelog.d/")' 'IGNORED_PARTS = ()' $DOD
bash $M D2 $H/dod-stop-gate.py 'AGENT_TOOLS = ("Agent", "Task")' 'AGENT_TOOLS = ("Agent",)' $DOD
bash $M D3 $H/dod-stop-gate.py 'VERIFIER_AGENTS = ("verifier", "reviewer", "code-reviewer")' 'VERIFIER_AGENTS = ("verifier", "reviewer")' $DOD
bash $M D5 $H/dod-stop-gate.py '        lines = lines[1:]' '        pass' $DOD
bash $M D6 $H/dod-stop-gate.py 'if clock() - start > DEADLINE_S:' 'if False:' $DOD
bash $M D7 $H/dod-stop-gate.py 'tool_input.get("file_path") or tool_input.get("notebook_path")' 'tool_input.get("file_path")' $DOD
bash $M D8 $H/dod-stop-gate.py 'if not after or latest_failed or test_failed:' 'if not after or latest_failed:' $DOD
bash $M D9 $H/dod-stop-gate.py 'env.get("ECC_HOOK_PROFILE") == "minimal"' 'False' $DOD
bash $M D10 $H/dod-stop-gate.py 'payload.get("stop_hook_active") or payload.get("stopHookActive")' 'payload.get("stop_hook_active")' $DOD
bash $M D11 $H/dod-stop-gate.py 'r"(^|[\s;&|(])(ruff\s+check|mypy|shellcheck|tsc|eslint)\b"' 'r"(^|[\s;&|(])(ruff\s+check|mypy|shellcheck|tsc)\b"' $DOD
bash $M RD1 $H/read-dedupe.py '(entry["q"] - 1) % EVERY == 0' '(entry["q"] - 1) % EVERY == 1' $RD
bash $M RD2 $H/read-dedupe.py 'paths.pop(key, None)  # WRITE-CLEARS' 'pass  # WRITE-CLEARS' $RD
bash $M MB1 $H/memory-budget.py 'if lines > INDEX_CUT_LINES or size > INDEX_CUT_BYTES:' 'if lines >= INDEX_CUT_LINES or size >= INDEX_CUT_BYTES:' $MB
bash $M MB2 $H/memory-budget.py 'if lines * 100 >= INDEX_CUT_LINES * pct or' 'if lines * 100 > INDEX_CUT_LINES * pct or' $MB
bash $M MB3 $H/memory-budget.py 'state = dict(list(state.items())[-KEEP_SESSIONS:])' 'state = dict(state)' $MB
bash $M MB4 $H/memory-budget.py '(lines > prev[0] or size > prev[1])' '(lines > prev[0])' $MB
bash $M MB5 $H/memory-budget.py 'if lvl == "ok" or not grew(load_state().get(session), lines, size):' 'if lvl == "ok":' $MB
bash $M MB6 $H/memory-budget.py 'return os.stat(path).st_uid == os.getuid()' 'return True' $MB
bash $M LD1 $H/loop-detect.py 'THRESHOLD = 3' 'THRESHOLD = 4' tests/test_loop_detect.py
bash $M LD2 $H/loop-detect.py 'WINDOW = 20' 'WINDOW = 200' tests/test_loop_detect.py
bash $M LD3 $H/loop-detect.py 'and key not in state["advised"]' 'and True' tests/test_loop_detect.py
bash $M LD4 $H/loop-detect.py 'os.environ.get("ECC_HOOK_PROFILE") == "minimal"' 'False' tests/test_loop_detect.py
bash $M LD5 $H/loop-detect.py 'sort_keys=True' 'sort_keys=False' tests/test_loop_detect.py
bash $M LD6 $H/loop-detect.py 'MAX_ADVISED = 50' 'MAX_ADVISED = 5000' tests/test_loop_detect.py
bash $M BC1 $H/brief-contract-gate.py 'if os.environ.get("ECC_HOOK_PROFILE", "standard") != "strict":' 'if False:' tests/test_brief_contract_gate.py
bash $M BC2 $H/brief-contract-gate.py 'EXEMPT = {"plan-design-critic", "plan-readiness-critic"}' 'EXEMPT = {"plan-design-critic"}' tests/test_brief_contract_gate.py
bash $M BC3 $H/brief-contract-gate.py 'CAP_RE = re.compile(r"(?i)\bat most \d+ words\b|scratchpad")' 'CAP_RE = re.compile(r"(?i)\bat most \d+ words\b")' tests/test_brief_contract_gate.py
bash $M BC4 $H/brief-contract-gate.py 'return 2, "brief-contract-gate: unreadable payload; failing closed."' 'return 0, ""' tests/test_brief_contract_gate.py
bash $M BC5 $H/brief-contract-gate.py 'GATED = {"Agent", "Task"}' 'GATED = {"Agent"}' tests/test_brief_contract_gate.py
bash $M GH1 src/claudekit/profiles.py '    "loop-detect": "loop-detect.py",
' '' tests/test_profiles.py tests/test_profiles_python_guards.py
bash $M GH2 src/claudekit/profiles.py '    "brief-contract-gate": "brief-contract-gate.py",
' '' tests/test_profiles.py tests/test_profiles_python_guards.py
