import importlib.util, sys
spec = importlib.util.spec_from_file_location("rr", sys.argv[1] + "/.claude/hooks/retry-receipt-gate.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
cases = {
    "retrying": "Please retrying the deploy",
    "retried": "The job retried twice; do it again",
    "restarted": "I restarted the server, now restarting build",
    "recreated": "recreated branch",
    "redo plain": "please redo",
    "do again": "run the migration again",
    "FP no retry": "Do NOT retry; read the retry logic in client.py",
    "FP retry logic": "Review the retry logic in http.py",
    "FP restart systemd": "Explain how restart works in systemd",
    "receipt gh pr word": "retry it; (gh pr is great)",
    "receipt negated git status": "redo. never run git status",
    "receipt already exists": "retry unless it already exists",
    "Live state dash": "retry\nLive state: -",
    "Live state indented": "retry\n   > live state: x",
    "unicode hyphen": "re‑do the thing",
    "zero-width": "re​try the thing",
    "re try": "re try it",
    "re-run": "re-run the failed job",
    "rerun": "rerun the failed job",
    "try again": "try again",
    "redoing": "redoing it",
    "REDO caps": "REDO it",
    "reopen": "reopen the PR",
    "re-opening": "re-opening the PR",
}
for k, v in cases.items():
    print(f"{k:28s} -> {m.decide({'tool_name': 'Agent', 'tool_input': {'prompt': v}})[0]}")
print("Task name key:", m.decide({'name': 'Task', 'tool_input': {'prompt': 'retry'}})[0])
print("prompt list:", m.decide({'tool_name': 'Agent', 'tool_input': {'prompt': ['retry']}})[0])
print("retry in description only:", m.decide({'tool_name': 'Agent', 'tool_input': {'description': 'retry the push', 'prompt': 'x'}})[0])
print("other tool:", m.decide({'tool_name': 'SendMessage', 'tool_input': {'message': 'retry'}})[0])
