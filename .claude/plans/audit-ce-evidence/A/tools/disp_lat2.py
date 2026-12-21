import resource, json, os, statistics, subprocess, sys, time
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
for prof in ("standard", "strict"):
    for name, c in cases.items():
        c = dict(c, hook_event_name="PreToolUse", session_id="lat", cwd=PROJ)
        env = dict(os.environ, ECC_HOOK_PROFILE=prof, CLAUDE_PROJECT_DIR=PROJ)
        ts = []; cs = []
        for i in range(5):
            c0 = resource.getrusage(resource.RUSAGE_CHILDREN); c0 = c0.ru_utime + c0.ru_stime; t = time.perf_counter()
            r = subprocess.run(["bash", D, "PreToolUse"], input=json.dumps(c), capture_output=True, text=True, env=env, cwd=PROJ, timeout=60)
            ts.append((time.perf_counter() - t) * 1000); c1 = resource.getrusage(resource.RUSAGE_CHILDREN); cs.append((c1.ru_utime + c1.ru_stime - c0) * 1000)
        print("%-9s %-18s wall median=%5.0fms max=%5.0fms cpu median=%5.0fms rc=%d err=%r" % (prof, name, statistics.median(ts), max(ts), statistics.median(cs), r.returncode, r.stderr[:70]))
