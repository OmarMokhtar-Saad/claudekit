import os, signal, subprocess, sys, time, glob
D = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/w"
env = dict(os.environ, HOME=D + "/home")
for sig in (signal.SIGINT, signal.SIGQUIT):
    P = f"{D}/lock/sigpy-{sig.name}"
    subprocess.run(["rm", "-rf", P]); os.makedirs(P + "/.claude")
    open(P + "/.claude/USER_FILE", "w").write("keepme")
    def pre():
        signal.signal(signal.SIGINT, signal.SIG_DFL); signal.signal(signal.SIGQUIT, signal.SIG_DFL)
    p = subprocess.Popen(["bash", "install.sh", P, "--yes", "--force"], cwd="/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/main/src", env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, preexec_fn=pre)
    for _ in range(400):
        if glob.glob(P + "/.claude.staging.*"): break
        time.sleep(0.05)
    time.sleep(0.3)
    p.send_signal(sig)
    rc = p.wait()
    err = p.stderr.read().decode()[-200:]
    print(sig.name, "rc", rc, sorted(os.listdir(P)), "USER_FILE", os.path.exists(P + "/.claude/USER_FILE"))
    print("  stderr tail:", err.strip().splitlines()[-1:] )
