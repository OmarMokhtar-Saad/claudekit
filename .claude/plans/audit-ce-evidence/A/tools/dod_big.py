import json, os, subprocess, sys, tempfile, time
HOOK = sys.argv[1]
def rec(role, content): return json.dumps({"type": role, "message": {"role": role, "content": content}})
def use(i, n, **k): return rec("assistant", [{"type": "tool_use", "id": i, "name": n, "input": k}])
def run(name, lines, raw_tail=None):
    d = tempfile.mkdtemp(); p = os.path.join(d, "t.jsonl")
    with open(p, "w") as f:
        f.write("\n".join(lines) + "\n")
        if raw_tail: f.write(raw_tail)
    env = dict(os.environ, ECC_HOOK_PROFILE="standard"); env.pop("CK_CONTEXT_WARN", None)
    t = time.time()
    r = subprocess.run([sys.executable, HOOK], input=json.dumps({"transcript_path": p}), env=env, capture_output=True, text=True, timeout=120)
    print("%-44s size=%.1fMiB rc=%d %.2fs %s" % (name, os.path.getsize(p)/1048576, r.returncode, time.time()-t, r.stderr.strip()[:60]))
E = use("e1", "Edit", file_path="/p/a.py")
tiny = rec("assistant", [{"type": "text", "text": "x"}])
fat = rec("assistant", [{"type": "text", "text": "x" * 4000}])
# 1. many tiny records, edit first then 8MiB of tiny records then nothing: window drops the edit
run("edit then 9MiB tiny (old edit dropped)", [E] + [tiny] * 140000)
# 2. edit near the end, window 8MiB of tiny before it
run("8MiB tiny then edit", [tiny] * 130000 + [E])
# 3. deadline: 8MiB of lines each a tool_use (heavier json)
heavy = [use("t%d" % i, "Read", file_path="/p/f%d.txt" % i) for i in range(60000)]
run("60k tool_use lines then edit", heavy + [E])
# 4. fat lines
run("2500 x 4KB then edit", [fat] * 2500 + [E])
# 5. huge single line > 8MiB containing the edit tail
run("one 12MiB line then edit", [rec("assistant", [{"type": "text", "text": "y" * 12000000}]), E])
# 6. truncated last line (partial write)
run("edit + partial trailing json", [E], raw_tail='{"type":"assistant","message":{"role":"as')
# 7. non-utf8 bytes
run("edit with invalid utf8 line", [E, "\xff\xfe garbage"])
# 8. edit tool_use huge input (MultiEdit big)
run("edit of 6MiB MultiEdit payload", [use("m1", "MultiEdit", file_path="/p/a.py", edits=[{"old_string": "a" * 3000000, "new_string": "b" * 3000000}])])
# 9. result with is_error but test passing later
# 10. recursion depth: deeply nested json line
run("deeply nested json line", [E, "[" * 100000 + "]" * 100000])
