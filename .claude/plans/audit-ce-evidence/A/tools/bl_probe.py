import json, os, subprocess, sys, tempfile, time
PROJ = sys.argv[1]
H = os.path.join(PROJ, ".claude/hooks")
def run(hook, payload, profile="strict", raw=None, extra=None):
    env = dict(os.environ, ECC_HOOK_PROFILE=profile, CLAUDE_PROJECT_DIR=PROJ)
    env.update(extra or {})
    if profile is None: env.pop("ECC_HOOK_PROFILE")
    r = subprocess.run([sys.executable, os.path.join(H, hook)], input=raw if raw is not None else json.dumps(payload), env=env, capture_output=True, text=True, timeout=30)
    return r
G = "brief-contract-gate.py"
GOOD = "## Objective\nx\n## Done when\ny\n## Scope\nz\n## Report\nat most 300 words"
def b(name, payload=None, profile="strict", raw=None):
    r = run(G, payload, profile, raw)
    print("%-44s rc=%d %s" % (name, r.returncode, (r.stderr.strip() or r.stdout.strip())[:90]))
def agent(prompt, **k): return {"tool_name": "Agent", "tool_input": dict({"prompt": prompt}, **k)}
print("== brief-contract-gate")
b("good brief strict", agent(GOOD))
b("good brief standard", agent("hi"), "standard")
b("empty prompt strict", agent(""))
b("empty prompt, profile unset", agent(""), None)
b("empty stdin strict", raw="")
b("garbage stdin strict", raw="{")
b("Task tool", {"tool_name": "Task", "tool_input": {"prompt": "x"}})
b("Bash tool strict (not gated)", {"tool_name": "Bash", "tool_input": {"command": "x"}})
b("name key instead of tool_name", {"name": "Agent", "tool_input": {"prompt": "x"}})
b("exempt critic", agent("Plan: p. Review it.", subagent_type="plan-design-critic"))
b("heading with trailing text", agent(GOOD.replace("## Scope", "## Scope (files)")))
b("heading CRLF line endings", agent(GOOD.replace("\n", "\r\n")))
b("heading bold", agent(GOOD.replace("## Objective", "**## Objective**")))
b("heading inside code fence only", agent("```\n" + GOOD + "\n```"))
b("lowercase headings", agent(GOOD.lower()))
b("'at most 300 words' only in Objective?", agent("## Objective\nat most 300 words\n## Done when\n.\n## Scope\n.\n## Report\n."))
b("scratchpad word anywhere ('scratchpad' sub)", agent(GOOD.replace("at most 300 words", "see my scratchpadding")))
b("Strict capital", agent("x"), "Strict")
b("' strict '", agent("x"), " strict ")
b("tool_input prompt non-string", {"tool_name": "Agent", "tool_input": {"prompt": 5}})
b("huge 5MB prompt", agent(GOOD + "x" * 5000000))
b("unicode headings / words", agent(GOOD + " 中文 é"))
b("prompt via 'description' only", {"tool_name": "Agent", "tool_input": {"description": "d"}})
b("Agent with run_in_background + good brief", agent(GOOD, run_in_background=True))
print("== loop-detect")
L = "loop-detect.py"
def l(sess, tool, **ti):
    r = run(L, {"session_id": sess, "tool_name": tool, "tool_input": ti}, "standard")
    return "ADV" if r.stdout.strip() else "-"
print("same x6", [l("a", "Read", file_path="/p/1") for _ in range(6)])
print("alternating A,B x4 each", [l("b", "Read", file_path="/p/%d" % (i % 2)) for i in range(8)])
print("A A B A (3 in window)", [l("c", "Bash", command=c) for c in ("a", "a", "b", "a")])
print("A + 17 other + A + A (A out of window?)", [l("d", "Bash", command=c) for c in ["a"] + ["z%d" % i for i in range(20)] + ["a", "a"]][-3:])
print("different key order same input", [l("e", "Edit", **kw) for kw in ({"a": 1, "b": 2}, {"b": 2, "a": 1}, {"a": 1, "b": 2})])
print("after advice, 4th..6th identical", [l("f", "Read", file_path="/q") for _ in range(7)])
print("different tool same input", [l("g", t, file_path="/q") for t in ("Read", "Edit", "Read", "Edit", "Read", "Edit")])
print("minimal profile silent", [run(L, {"session_id": "m", "tool_name": "Read", "tool_input": {"file_path": "/m"}}, "minimal").stdout.strip() != "" for _ in range(4)])
print("Minimal profile", [run(L, {"session_id": "mm", "tool_name": "Read", "tool_input": {"file_path": "/m"}}, "Minimal").stdout.strip() != "" for _ in range(4)])
for raw in ["", "{", "[]", "null", '{"tool_name":"Read"}', '{"tool_name":"Read","tool_input":[]}', '{"session_id":["x"],"tool_name":"Read","tool_input":{"a":1}}']:
    r = run(L, None, "standard", raw)
    print("malformed", repr(raw[:40]), r.returncode, repr(r.stdout[:20]), repr(r.stderr[:60]))
rt = os.path.join(PROJ, ".claude/runtime")
print("state files", sorted(os.listdir(rt))[:4], len(os.listdir(rt)))
print("sess traversal", end=" "); l("../../evil", "Read", file_path="/t"); print(sorted(x for x in os.listdir(rt) if "evil" in x))
# corrupt state
open(os.path.join(rt, "loop-detect-corrupt.json"), "w").write("{bad")
print("corrupt state", [l("corrupt", "Read", file_path="/c") for _ in range(3)])
open(os.path.join(rt, "loop-detect-wrong.json"), "w").write('{"calls": 5, "advised": []}')
print("wrong-type state", [l("wrong", "Read", file_path="/c") for _ in range(3)])
# huge input
t = time.time(); r = run(L, {"session_id": "big", "tool_name": "Write", "tool_input": {"content": "x" * 8000000}}, "standard"); print("huge 8MB input rc", r.returncode, "%.2fs" % (time.time() - t))
# unicode
print("unicode input", [l("u", "Read", file_path="/p/ü中") for _ in range(3)])
# read-only runtime dir
os.chmod(rt, 0o500)
r = run(L, {"session_id": "ro", "tool_name": "Read", "tool_input": {"a": 1}}, "standard"); print("ro runtime dir rc", r.returncode, repr(r.stderr[:60])); os.chmod(rt, 0o700)
# concurrency
ps = [subprocess.Popen([sys.executable, os.path.join(H, L)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=dict(os.environ, ECC_HOOK_PROFILE="standard", CLAUDE_PROJECT_DIR=PROJ), text=True) for _ in range(12)]
for q in ps: q.stdin.write(json.dumps({"session_id": "race", "tool_name": "Read", "tool_input": {"a": 1}})); q.stdin.close()
outs = [q.stdout.read() for q in ps]; [q.wait() for q in ps]
print("race: advisories emitted", sum(1 for o in outs if o.strip()), "calls recorded", len(json.load(open(os.path.join(rt, "loop-detect-race.json")))["calls"]), "of 12")
