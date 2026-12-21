"""N9 probe. Run: HOME=<root>/r5/home-n9 PYTHONPATH=<p>/.claude/operations/scripts python3 probe-n9.py"""
import os, sys, tempfile
R = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/C"
assert os.environ["HOME"].startswith(R), os.environ["HOME"]
import fleet_sync_config as CFG
import fleet_sync_carry as C
print("module:", C.__file__.replace(R + "/", ""))
print("PRIVATE_STACKS:", CFG.PRIVATE_STACKS, "| STACKS['r'] =", repr(CFG.STACKS["r"]))
cr = R + "/r5/n9-cr.md"
open(cr, "w").write("x\n" + CFG.ROUTING_ANCHOR + "\ny\n")
for dry in (True, False):
    try:
        print("carry_routing_lines(stacks=%r, dry=%s) ->" % (CFG.STACKS["r"], dry), C.carry_routing_lines(cr, CFG.STACKS["r"], dry))
    except BaseException as e:
        print("RAISED", type(e).__name__, str(e)[:100])
