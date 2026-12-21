import json, os, subprocess, sys, time
PROJ = sys.argv[1]
H = os.path.join(PROJ, ".claude/hooks/batch-reads-nudge.py")
env = dict(os.environ, CLAUDE_PROJECT_DIR=PROJ, ECC_HOOK_PROFILE="standard")
for shape, mk in (("echo y*N", lambda n: "echo " + "y" * n), ("y*N (no space)", lambda n: "y" * n), ("'a ' * N/2", lambda n: "a " * (n // 2)), ("'a/'*N/2", lambda n: "a/" * (n // 2))):
    for n in (50000, 100000, 200000, 400000):
        p = json.dumps({"hook_event_name": "PostToolUse", "session_id": "bs", "tool_name": "Bash", "tool_input": {"command": mk(n)}})
        t = time.time()
        try:
            r = subprocess.run([sys.executable, H], input=p, env=env, capture_output=True, text=True, timeout=40)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            rc = "TIMEOUT40"
        print("%-16s n=%-7d rc=%s %.2fs" % (shape, n, rc, time.time() - t), flush=True)
