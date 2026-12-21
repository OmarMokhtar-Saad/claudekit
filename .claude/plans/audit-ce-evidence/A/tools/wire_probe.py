import json, os, re, subprocess, sys, tempfile, time
PROJ = sys.argv[1]
s = json.load(open(os.path.join(PROJ, ".claude/settings.json")))
d = tempfile.mkdtemp()
tp = os.path.join(d, "t.jsonl")
lines = [json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": "/p/a.py"}}]}})]
open(tp, "w").write("\n".join(lines) + "\n")
payloads = {
    "Stop": {"hook_event_name": "Stop", "session_id": "sx", "transcript_path": tp, "cwd": PROJ, "stop_hook_active": False},
    "PostToolUse": {"hook_event_name": "PostToolUse", "session_id": "sx", "transcript_path": tp, "cwd": PROJ,
                    "tool_name": "Read", "tool_input": {"file_path": "/p/a.py"}, "tool_response": {"type": "text", "file": {"filePath": "/p/a.py", "content": "x"}}},
}
which = sys.argv[2:]  # substrings of script names
for ev in ("Stop", "PostToolUse"):
    for g in s["hooks"].get(ev, []):
        for h in g["hooks"]:
            names = re.findall(r"([\w.-]+\.(?:py|sh))", h["command"])
            if which and not any(w in n for n in names for w in which):
                continue
            for prof in ("minimal", "standard", "strict"):
                env = dict(os.environ, ECC_HOOK_PROFILE=prof, CLAUDE_PROJECT_DIR=PROJ)
                t0 = time.time()
                try:
                    r = subprocess.run(["bash", "-c", h["command"]], input=json.dumps(payloads[ev]), env=env, cwd=PROJ,
                                       capture_output=True, text=True, timeout=30)
                    print("%-12s %-22s %-8s rc=%d %.2fs out=%r err=%r" % (ev, names[:1], prof, r.returncode, time.time() - t0, r.stdout[:60], r.stderr[:80]))
                except subprocess.TimeoutExpired:
                    print(ev, names, prof, "TIMEOUT")
