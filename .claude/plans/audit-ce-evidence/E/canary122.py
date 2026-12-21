import importlib.util, subprocess, sys, time, os
spec = importlib.util.spec_from_file_location("sm", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import claudekit; print("claudekit", claudekit.__file__)
pad = ["x" * 50] * 120  # ~6KB of argv before --model
p = subprocess.Popen(["/usr/local/bin/python3", "-c", "import time; time.sleep(25)", *pad, "--model", "fable-late"])
time.sleep(1)
try:
    print("pid", p.pid, "args_len", len(m._args_from_ps(p.pid)))
    print("from_argv ->", m._from_argv(str(p.pid)))
    # spaces in an earlier arg containing a fake flag (ps path splits on whitespace)
finally:
    p.kill()
q = subprocess.Popen(["/usr/local/bin/python3", "-c", "import time; time.sleep(25)", "--append-system-prompt", "note --model injected", "--model", "real"])
time.sleep(1)
try:
    print("quoted-fake-flag from_argv ->", m._from_argv(str(q.pid)))
finally:
    q.kill()
