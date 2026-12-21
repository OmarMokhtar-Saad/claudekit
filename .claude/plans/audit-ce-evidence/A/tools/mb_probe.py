import json, os, subprocess, sys, tempfile, threading, time
ROOT = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/A"
HOOK = ROOT + "/freshproj/.claude/hooks/memory-budget.py"
W = tempfile.mkdtemp(dir=ROOT + "/mbwork")
def idx(content, name="m"):
    d = os.path.join(W, name); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "MEMORY.md"), "wb").write(content); return d
def run(event, mdir, sess="s", state=None, env_extra=None, raw=None, args=None):
    env = dict(os.environ, CK_MEMORY_DIR=mdir or "", CK_MEMORY_STATE_DIR=state or os.path.join(W, "st"))
    env.update(env_extra or {})
    p = raw if raw is not None else json.dumps({"hook_event_name": event, "session_id": sess})
    r = subprocess.run([sys.executable, HOOK] + (args or ["--event", event]), input=p, env=env, capture_output=True, text=True, timeout=30)
    o = r.stdout.strip()
    try: o = json.loads(o); o = (o.get("systemMessage") or o["hookSpecificOutput"]["additionalContext"])[:70]
    except Exception: o = o[:70]
    return "rc=%d %s %s" % (r.returncode, repr(o), r.stderr.strip()[:50])
def lines(n, w=10): return b"".join(b"- line %d %s\n" % (i, b"x" * w) for i in range(n))
print("== boundaries (SessionStart)")
for n in (159, 160, 199, 200, 201):
    print("lines", n, run("SessionStart", idx(lines(n), "L%d" % n)))
for sz in (19999, 20000, 24999, 25000, 25001):
    body = b"x" * (sz - 1) + b"\n"
    print("bytes", sz, run("SessionStart", idx(body, "B%d" % sz)))
print("empty file", run("SessionStart", idx(b"", "empty")))
print("only newlines x250", run("SessionStart", idx(b"\n" * 250, "nl")))
print("CRLF 201 lines", run("SessionStart", idx(b"a\r\n" * 201, "crlf")))
print("CR-only 201 lines", run("SessionStart", idx(b"a\r" * 201, "cr")))
print("no trailing newline 200 lines", run("SessionStart", idx(b"\n".join([b"a"] * 200), "nonl")))
print("unicode 12500 x 2-byte chars (1 line, 25000 bytes)", run("SessionStart", idx("é".encode() * 12500, "u2")))
print("unicode CJK 8334 x 3-byte (25002 bytes)", run("SessionStart", idx("中".encode() * 8334 + b"\n", "u3")))
print("invalid utf8 bytes 201 lines", run("SessionStart", idx(b"\xff\xfe\n" * 201, "bad")))
t = time.time(); print("huge 60MB one-line index", run("SessionStart", idx(b"x" * 60000000, "huge")), "%.2fs" % (time.time() - t))
t = time.time(); print("huge 2M lines", run("SessionStart", idx(b"a\n" * 2000000, "huge2")), "%.2fs" % (time.time() - t))
os.makedirs(os.path.join(W, "dirm"), exist_ok=True); os.makedirs(os.path.join(W, "dirm", "MEMORY.md"), exist_ok=True)
print("MEMORY.md is a directory", run("SessionStart", os.path.join(W, "dirm")))
d = idx(lines(250), "perm"); os.chmod(d + "/MEMORY.md", 0)
print("unreadable MEMORY.md (250 lines)", run("SessionStart", d)); os.chmod(d + "/MEMORY.md", 0o644)
os.symlink(idx(lines(250), "tgt") + "/MEMORY.md", os.path.join(W, "lnk.md")) if False else None
print("missing dir", run("SessionStart", W + "/nope"))
print("no CK_MEMORY_DIR, no transcript", run("SessionStart", ""))
print("== env knobs (index 150 lines = 75%)")
d150 = idx(lines(150), "k150")
for v in ("", "80", "70", "0", "-5", "abc", "150", "1000", " 70 "):
    print("CK_MEMORY_WARN_PCT=%r" % v, run("SessionStart", d150, env_extra={"CK_MEMORY_WARN_PCT": v}))
print("CK_MEMORY_BUDGET=off over index", run("SessionStart", idx(lines(250), "o"), env_extra={"CK_MEMORY_BUDGET": "off"}))
print("CK_MEMORY_BUDGET=OFF", run("SessionStart", idx(lines(250), "o"), env_extra={"CK_MEMORY_BUDGET": "OFF"}))
print("== Stop growth logic")
st = os.path.join(W, "st2"); d = idx(lines(150), "g")
print("Stop with NO SessionStart baseline, index over", run("Stop", idx(lines(250), "g2"), sess="nb", state=st))
print("SessionStart ok(100) then grow to 250 then Stop", end=" ")
dd = idx(lines(100), "g3"); run("SessionStart", dd, sess="gr", state=st); open(dd + "/MEMORY.md", "wb").write(lines(250))
print(run("Stop", dd, sess="gr", state=st)); print("  Stop again (nudge once)", run("Stop", dd, sess="gr", state=st))
print("SessionStart over(250) then Stop unchanged", end=" "); dd = idx(lines(250), "g4"); print(run("SessionStart", dd, sess="gr2", state=st), "| Stop:", run("Stop", dd, sess="gr2", state=st))
print("SessionStart over(250) then grow 260 then Stop", end=" "); open(dd + "/MEMORY.md", "wb").write(lines(260)); print(run("Stop", dd, sess="gr2", state=st))
print("session_id missing: SessionStart then grow then Stop", end=" "); dd = idx(lines(100), "g5"); run("SessionStart", dd, sess="", state=st, raw=json.dumps({"hook_event_name": "SessionStart"})); open(dd + "/MEMORY.md", "wb").write(lines(250)); print(run("Stop", dd, state=st, raw=json.dumps({"hook_event_name": "Stop"})))
print("shrink then regrow", end=" "); dd = idx(lines(250), "g6"); run("SessionStart", dd, sess="sh", state=st); open(dd + "/MEMORY.md", "wb").write(lines(50)); a = run("Stop", dd, sess="sh", state=st); open(dd + "/MEMORY.md", "wb").write(lines(255)); print(a, "|", run("Stop", dd, sess="sh", state=st))
print("== state dir")
ro = os.path.join(W, "rostate"); os.makedirs(ro); os.chmod(ro, 0o500)
print("read-only state dir, SessionStart over", run("SessionStart", idx(lines(250), "r"), state=ro)); os.chmod(ro, 0o700)
cs = os.path.join(W, "corrupt"); os.makedirs(cs); open(cs + "/state.json", "w").write("{bad")
print("corrupt state.json then Stop", run("Stop", idx(lines(250), "c"), sess="x", state=cs))
big = os.path.join(W, "bigstate"); os.makedirs(big, mode=0o700); json.dump({"s%d" % i: [1, 1] for i in range(5000)}, open(big + "/state.json", "w"))
run("SessionStart", idx(lines(10), "bs"), sess="new", state=big); print("state keeps <=200 sessions:", len(json.load(open(big + "/state.json"))))
print("state dir default (no CK_MEMORY_STATE_DIR) path:", end=" ")
env = dict(os.environ); env.pop("CK_MEMORY_STATE_DIR", None); env["TMPDIR"] = W + "/tmpd"; os.makedirs(env["TMPDIR"], exist_ok=True)
env["CK_MEMORY_DIR"] = idx(lines(10), "dflt")
subprocess.run([sys.executable, HOOK, "--event", "SessionStart"], input=json.dumps({"session_id": "q"}), env=env, capture_output=True, text=True)
print(os.listdir(W + "/tmpd"))
print("== concurrency: 12 parallel SessionStart distinct sessions, one state file")
cst = os.path.join(W, "cc"); dd = idx(lines(10), "cc")
ps = [subprocess.Popen([sys.executable, HOOK, "--event", "SessionStart"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=dict(os.environ, CK_MEMORY_DIR=dd, CK_MEMORY_STATE_DIR=cst), text=True) for _ in range(12)]
for i, q in enumerate(ps): q.stdin.write(json.dumps({"session_id": "c%d" % i})); q.stdin.close()
[q.wait() for q in ps]
sj = json.load(open(cst + "/state.json")); print("sessions recorded", len(sj), "of 12; leftover tmp files:", [f for f in os.listdir(cst) if f != "state.json"])
print("== malformed stdin / args")
for raw in ["", "{", "[]", "null", '{"hook_event_name":"Stop","session_id":{"a":1}}', '{"hook_event_name":"Stop","session_id":5}', '{"hook_event_name":"Stop","transcript_path":5}']:
    print(repr(raw[:45]), run("Stop", idx(lines(250), "mal"), raw=raw, args=[]))
print("--event with no value", run("Stop", idx(lines(250), "ev"), args=["--event"]))
def probe(args, mdir=None):
    r = subprocess.run([sys.executable, HOOK] + args, env=dict(os.environ, CK_MEMORY_DIR=mdir or ""), capture_output=True, text=True, timeout=20)
    return "rc=%d out=%r err=%r" % (r.returncode, r.stdout.strip()[:90], r.stderr.strip()[:60])
print("probe found", probe(["--probe"], idx(lines(10), "pr")))
print("probe none", probe(["--probe"]))
print("probe --json", probe(["--probe", "--json"], idx(lines(10), "pr")))
print("probe --memory-dir no value", probe(["--probe", "--memory-dir"]))
print("probe --memory-dir X", probe(["--probe", "--memory-dir", idx(lines(10), "pr")]))
