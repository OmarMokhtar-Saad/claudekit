import json, os, resource, subprocess, sys, time
PROJ = sys.argv[1]
H = os.path.join(PROJ, ".claude/hooks/batch-reads-nudge.py")
env = dict(os.environ, CLAUDE_PROJECT_DIR=PROJ, ECC_HOOK_PROFILE="standard")
def cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN); return r.ru_utime + r.ru_stime
for n in (25000, 50000, 100000, 200000):
    p = json.dumps({"hook_event_name": "PostToolUse", "session_id": "cs", "tool_name": "Bash", "tool_input": {"command": "echo " + "y" * n}})
    c0 = cpu(); t = time.time()
    r = subprocess.run([sys.executable, H], input=p, env=env, capture_output=True, text=True, timeout=100)
    print("echo y*%-7d rc=%d cpu=%.2fs wall=%.2fs" % (n, r.returncode, cpu() - c0, time.time() - t), flush=True)
# baseline: the same hook with a normal command
p = json.dumps({"hook_event_name": "PostToolUse", "session_id": "cs", "tool_name": "Bash", "tool_input": {"command": "echo hi"}})
c0 = cpu(); subprocess.run([sys.executable, H], input=p, env=env, capture_output=True, text=True); print("echo hi cpu=%.2fs" % (cpu() - c0))
