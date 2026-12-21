import json, os, subprocess, sys, tempfile
HOOK = sys.argv[1]
for trial in range(5):
    PROJ = tempfile.mkdtemp()
    env = dict(os.environ, CLAUDE_PROJECT_DIR=PROJ)
    p = json.dumps({"session_id":"race","tool_name":"Read","tool_input":{"file_path":"/p/a.py"}})
    ps = [subprocess.Popen([sys.executable, HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True) for _ in range(12)]
    for q in ps: q.stdin.write(p); q.stdin.close()
    for q in ps: q.wait()
    sd = os.path.join(PROJ, ".claude/hooks/.state"); f = os.listdir(sd)[0]
    d = json.load(open(os.path.join(sd, f)))
    s = json.dumps(d)
    print("trial", trial, "state:", s[:160])
