import json, os, statistics, subprocess, sys, time
PROJ = sys.argv[1]
D = os.path.join(PROJ, ".claude/hooks/dispatch.sh")
cases = {
    "noop NoSuchTool": {"tool_name": "NoSuchTool", "tool_input": {}},
    "Bash ls": {"tool_name": "Bash", "tool_input": {"command": "ls"}},
    "Bash git commit": {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}},
    "Read": {"tool_name": "Read", "tool_input": {"file_path": os.path.join(PROJ, "x.py")}},
    "Edit": {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(PROJ, "x.py"), "old_string": "a", "new_string": "b"}},
    "Task": {"tool_name": "Task", "tool_input": {"subagent_type": "explore", "prompt": "x"}},
}
for prof in ("standard", "strict", "minimal"):
    for name, c in cases.items():
        c = dict(c, hook_event_name="PreToolUse", session_id="lat", cwd=PROJ)
        env = dict(os.environ, ECC_HOOK_PROFILE=prof, CLAUDE_PROJECT_DIR=PROJ)
        ts = []
        for i in range(7):
            t = time.perf_counter()
            r = subprocess.run(["bash", D, "PreToolUse"], input=json.dumps(c), capture_output=True, text=True, env=env, cwd=PROJ, timeout=60)
            ts.append((time.perf_counter() - t) * 1000)
        print("%-9s %-18s median=%5.0fms max=%5.0fms rc=%d err=%r" % (prof, name, statistics.median(ts), max(ts), r.returncode, r.stderr[:70]))
