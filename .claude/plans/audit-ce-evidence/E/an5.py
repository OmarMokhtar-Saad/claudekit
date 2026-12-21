"""List git procs near the tag-create event (any worktree), with ancestry."""
import json, sys
path = sys.argv[1]
ev = []
with open(path, errors="replace") as fh:
    for line in fh:
        e = json.loads(line)
        ev.append(e)
tsid = None
for e in ev:
    if e.get("event") == "start" and "tag" in e.get("argv", []) and "-a" in e["argv"]:
        tsid = e["sid"]; t0 = e["time"]
print("tag sid", tsid, t0)
for e in ev:
    if e.get("event") == "start" and e.get("sid") != tsid and e["time"] >= t0 and e["time"] < t0[:-9] + "99":
        pass
seen = {}
for e in ev:
    if e.get("event") == "start":
        seen[e["sid"]] = e
for sid, e in seen.items():
    if abs(int(e["time"][17:19]) - int(t0[17:19])) <= 1 and e["time"][:17] == t0[:17]:
        print(e["time"][11:26], sid[-18:], " ".join(e["argv"][1:7])[:150])
