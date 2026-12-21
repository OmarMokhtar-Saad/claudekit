"""Analyse trace2.json: git procs whose worktree/gitdir is the checkout, by command."""
import json, sys, collections
path, checkout = sys.argv[1], sys.argv[2]
starts = {}
cnt = collections.Counter()
nlines = bad = 0
with open(path, errors="replace") as fh:
    for line in fh:
        nlines += 1
        try:
            e = json.loads(line)
        except Exception:
            bad += 1
            continue
        ev = e.get("event")
        sid = e.get("sid")
        if ev == "def_repo":
            wt = e.get("worktree", "")
            starts.setdefault(sid, {})["wt"] = wt
        elif ev == "start":
            starts.setdefault(sid, {})["argv"] = e.get("argv", [])
        elif ev == "cmd_name":
            starts.setdefault(sid, {})["cmd"] = e.get("name")
for sid, d in starts.items():
    if d.get("wt") == checkout:
        argv = d.get("argv", [])
        key = d.get("cmd") or (argv[1] if len(argv) > 1 else "?")
        extra = " ".join(a for a in argv[1:5] if a.startswith("--no-optional") or a == "--porcelain")
        cnt[(key, extra)] += 1
print("lines", nlines, "bad", bad, "git procs", len(starts))
for k, v in sorted(cnt.items(), key=lambda x: -x[1]):
    print(v, k)
