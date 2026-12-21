"""fleet-sync probes. Run: PYTHONPATH=<p>/.claude/operations/scripts HOME=<root>/home3 python3 probe-fs.py"""
import os, sys, tempfile, json, importlib, traceback
R = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C"
W = R + "/r4/fs-work"
os.makedirs(W, exist_ok=True)
import fleet_sync_carry as C
import fleet_sync_config as CFG

print("module under test:", C.__file__.replace(R + "/", ""))
anchor = CFG.ROUTING_ANCHOR


def attempt(label, fn):
    try:
        print(label, "->", fn())
    except BaseException as e:
        print(label, "-> RAISED", type(e).__name__, str(e)[:100])


# 1. unknown stack from fleet-private.json
cr = W + "/cr1.md"
open(cr, "w").write("x\n" + anchor + "\ny\n")
attempt("P1 unknown stack 'go' (dry)", lambda: C.carry_routing_lines(cr, ["go"], True))
# 2. non-UTF8 code-reviewer.md
cr2 = W + "/cr2.md"
open(cr2, "wb").write(b"\xff\xfe bad " + anchor.encode() + b"\n")
attempt("P2 non-utf8 routing file (real)", lambda: C.carry_routing_lines(cr2, ["python"], False))
# 3. non-UTF8 settings.json
pd = W + "/proj"
os.makedirs(pd + "/.claude", exist_ok=True)
open(pd + "/.claude/settings.json", "wb").write(b'{"a": "\xff"}')
attempt("P3 non-utf8 settings.json (real)", lambda: C.carry_autocompact_window(pd, 100000, False))
attempt("P3b same, dry", lambda: C.carry_autocompact_window(pd, 100000, True))
# 4. symlinked settings.json is replaced by a regular file
pd2 = W + "/proj2"
os.makedirs(pd2 + "/.claude", exist_ok=True)
shared = W + "/shared-settings.json"
open(shared, "w").write('{\n  "a": 1\n}\n')
link = pd2 + "/.claude/settings.json"
if os.path.lexists(link):
    os.remove(link)
os.symlink(shared, link)
print("P4 before: islink =", os.path.islink(link))
print("P4 result:", C.carry_autocompact_window(pd2, 100000, False))
print("P4 after: islink =", os.path.islink(link), "| shared file untouched =", open(shared).read() == '{\n  "a": 1\n}\n')
# 5. symlinked code-reviewer.md
shared2 = W + "/shared-cr.md"
open(shared2, "w").write("x\n" + anchor + "\ny\n")
cr3 = W + "/cr3.md"
if os.path.lexists(cr3):
    os.remove(cr3)
os.symlink(shared2, cr3)
print("P5 result:", C.carry_routing_lines(cr3, ["python"], False))
print("P5 after: islink =", os.path.islink(cr3), "| shared updated =", "gap-lens" in open(shared2).read())
# 6. single-line + BOM settings
for label, content in (("oneline", '{"a":1}'), ("bom", '﻿{\n "a":1\n}\n'), ("array", "[]"), ("empty-obj", "{}")):
    p = W + "/p_" + label
    os.makedirs(p + "/.claude", exist_ok=True)
    open(p + "/.claude/settings.json", "w", encoding="utf-8").write(content)
    print("P6", label, "->", C.carry_autocompact_window(p, 100000, False)[1][:70], "|", repr(open(p + "/.claude/settings.json", encoding="utf-8").read()[:60]))
