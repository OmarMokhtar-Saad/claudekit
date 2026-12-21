import json, os, re, subprocess, sys, tempfile, time
PROJ = sys.argv[1]
s = json.load(open(os.path.join(PROJ, ".claude/settings.json")))
env0 = dict(os.environ, CLAUDE_PROJECT_DIR=PROJ, ECC_HOOK_PROFILE="standard")
def payload(tool, n):
    ti = {"file_path": os.path.join(PROJ, "a.py"), "content": "x" * n, "command": "echo " + "y" * n}
    return json.dumps({"hook_event_name": "PostToolUse", "session_id": "pt", "tool_name": tool, "tool_input": ti,
                       "tool_response": {"output": "z" * n}, "cwd": PROJ})
open(os.path.join(PROJ, "a.py"), "w").write("x=1\n")
for e in s["hooks"]["PostToolUse"]:
    for h in e["hooks"]:
        cmd = h["command"]; tmo = h.get("timeout")
        m = re.search(r"hooks/([\w.-]+)", cmd); name = m.group(1) if m else cmd[:40]
        for tool, n in (("Edit", 100), ("Write", 8000000), ("Bash", 8000000)):
            t = time.time()
            try:
                r = subprocess.run(["bash", "-c", cmd], input=payload(tool, n), env=env0, capture_output=True, text=True, timeout=60, cwd=PROJ)
                rc = r.returncode; err = r.stderr.strip()[:50]
            except subprocess.TimeoutExpired:
                rc, err = "TIMEOUT60", ""
            dt = time.time() - t
            flag = " **OVER settings timeout**" if tmo and dt > tmo else ""
            print("%-30s tmo=%-4s %-5s %.1fMB rc=%s %.2fs %s%s" % (name, tmo, tool, n / 1e6, rc, dt, err, flag))
