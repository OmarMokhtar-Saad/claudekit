"""Show argv/cwd/parent chain for write-ish git procs in the checkout."""
import json, sys
path, checkout = sys.argv[1], sys.argv[2]
RO = {"rev-parse", "ls-files", "check-ignore", "show", "log", "ls-tree", "cat-file", "diff", "status", "rev-list", "config", "for-each-ref", "symbolic-ref", "describe", "branch", "merge-base", "remote"}
info = {}
with open(path, errors="replace") as fh:
    for line in fh:
        e = json.loads(line)
        sid = e.get("sid")
        d = info.setdefault(sid, {})
        ev = e.get("event")
        if ev == "def_repo":
            d["wt"] = e.get("worktree")
        elif ev == "start":
            d["argv"] = e.get("argv")
        elif ev == "cmd_name":
            d["cmd"] = e.get("name"); d["hier"] = e.get("hierarchy")
        elif ev == "cmd_ancestry":
            d["anc"] = e.get("ancestry")
        elif ev == "exit":
            d["code"] = e.get("code")
        elif ev == "def_param" and e.get("param") == "cwd":
            d["cwd"] = e.get("value")
for sid, d in info.items():
    if d.get("wt") == checkout and d.get("cmd") not in RO:
        print(d.get("cmd"), "argv=", d.get("argv"), "code=", d.get("code"), "anc=", d.get("anc"), "cwd=", d.get("cwd"))
