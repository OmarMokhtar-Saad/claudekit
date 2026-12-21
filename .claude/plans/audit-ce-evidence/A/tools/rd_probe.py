import json, os, subprocess, sys, tempfile, threading
HOOK = sys.argv[1]
PROJ = tempfile.mkdtemp()
def call(tool, session="s1", env_extra=None, **ti):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=PROJ, ECC_HOOK_PROFILE="standard")
    env.update(env_extra or {})
    p = {"hook_event_name": "PostToolUse", "session_id": session, "tool_name": tool, "tool_input": ti}
    r = subprocess.run([sys.executable, HOOK], input=json.dumps(p), env=env, capture_output=True, text=True, timeout=30)
    return r
def hint(r): return "HINT" if r.stdout.strip() else "-"
print("== 1 basic: reads of same file")
print([hint(call("Read", file_path="/p/a.py")) for _ in range(5)])
print("== 2 relative vs absolute vs dot path vs symlink spelled")
print([hint(call("Read", session="s2", file_path=f)) for f in ("/p/b.py", "/p/./b.py", "/p//b.py", "/p/x/../b.py", "/p/b.py")])
print("== 3 case variants (macOS case-insensitive fs)")
print([hint(call("Read", session="s3", file_path=f)) for f in ("/p/C.py", "/p/c.py", "/P/C.PY", "/p/C.py")])
print("== 4 sibling ranges non overlapping")
print([hint(call("Read", session="s4", file_path="/p/d.py", offset=o, limit=100)) for o in (1, 101, 201, 301)])
print("== 5 write clears")
print([hint(call(t, session="s5", file_path="/p/e.py")) for t in ("Read", "Read", "Edit", "Read", "Read")])
print("== 6 Bash sed -i does not clear (state unchanged)")
print([hint(call(t, session="s6", file_path="/p/f.py", **({"command": "sed -i x f.py"} if t == "Bash" else {}))) for t in ("Read", "Read", "Bash", "Read")])
print("== 7 hint text of 3rd read")
r = [call("Read", session="s7", file_path="/p/g.py") for _ in range(3)][-1]
print(r.stdout.strip()[:300])
print("== 8 failed read (tool_response error) still counted")
def failed_read(i):
    p = {"hook_event_name": "PostToolUse", "session_id": "s8", "tool_name": "Read", "tool_input": {"file_path": "/p/missing.py"}, "tool_response": "File does not exist."}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=PROJ)
    return subprocess.run([sys.executable, HOOK], input=json.dumps(p), env=env, capture_output=True, text=True).stdout.strip()[:30]
print([bool(failed_read(i)) for i in range(3)])
print("== 9 malformed inputs rc/out")
for raw in ["", "{", "[]", "null", '{"tool_name":"Read"}', '{"tool_name":"Read","tool_input":[]}', '{"tool_name":"Read","tool_input":{"file_path":5}}', '{"tool_name":"Read","tool_input":{"file_path":"/p/z.py","offset":"5","limit":true}}', '{"tool_name":"Read","tool_input":{"file_path":"/p/z.py","offset":1e30,"limit":1e30}}', '{"tool_name":"Read","session_id":{"a":1},"tool_input":{"file_path":"/p/z.py"}}']:
    r = subprocess.run([sys.executable, HOOK], input=raw, env=dict(os.environ, CLAUDE_PROJECT_DIR=PROJ), capture_output=True, text=True)
    print(repr(raw[:50]), r.returncode, repr(r.stdout[:30]), repr(r.stderr[:80]))
print("== 10 unicode path + session")
print([hint(call("Read", session="séssion-中", file_path="/p/ü中.py")) for _ in range(3)])
print("== 11 session id traversal / collisions")
call("Read", session="../../evil", file_path="/p/h.py")
print(sorted(os.listdir(os.path.join(PROJ, ".claude/hooks/.state"))))
print([hint(call("Read", session="a/b", file_path="/p/i.py")) for _ in range(2)] , [hint(call("Read", session="ab", file_path="/p/i.py"))])
print("== 12 concurrent: 6 parallel reads of same file then count")
sess = "conc"
res = []
def w():
    res.append(call("Read", session=sess, file_path="/p/conc.py"))
ts = [threading.Thread(target=w) for _ in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
st = json.load(open(os.path.join(PROJ, ".claude/hooks/.state/read-dedupe-conc.json")))
print("reads recorded:", st["paths"]["/p/conc.py"]["reads"], "of 8; hints:", sum(1 for r in res if r.stdout.strip()))
print("== 13 opt-out")
print([hint(call("Read", session="s13", env_extra={"CK_NO_READ_DEDUPE": "1"}, file_path="/p/j.py")) for _ in range(4)])
print("CK_NO_READ_DEDUPE=0 :", [hint(call("Read", session="s14", env_extra={"CK_NO_READ_DEDUPE": "0"}, file_path="/p/j.py")) for _ in range(4)])
print("== 14 profile minimal ignored?")
print([hint(call("Read", session="s15", env_extra={"ECC_HOOK_PROFILE": "minimal"}, file_path="/p/k.py")) for _ in range(3)])
print("== 15 state dir perms / corrupt state recovery")
sp = os.path.join(PROJ, ".claude/hooks/.state/read-dedupe-s16.json")
open(sp, "w").write("{corrupt")
print([hint(call("Read", session="s16", file_path="/p/l.py")) for _ in range(3)])
print("== 16 read-only state dir")
os.chmod(os.path.join(PROJ, ".claude/hooks/.state"), 0o500)
r = call("Read", session="s17", file_path="/p/m.py")
print(r.returncode, repr(r.stderr[:80]))
os.chmod(os.path.join(PROJ, ".claude/hooks/.state"), 0o700)
print("== 17 state file count growth: sessions never pruned")
print(len(os.listdir(os.path.join(PROJ, ".claude/hooks/.state"))), "files")
