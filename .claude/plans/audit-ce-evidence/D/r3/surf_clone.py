import json, os, sys
D = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D"
sys.path.insert(0, D + "/clone/scripts")
import evalcassette as ec
print("ROOT", ec.ROOT)
for p in sorted(os.listdir(ec.CASSETTES_DIR)):
    if not p.endswith(".json"):
        continue
    cas = json.load(open(os.path.join(ec.CASSETTES_DIR, p)))
    d = json.load(open(os.path.join(D, "fresh/evals/definitions", p)))
    cur = ec.prompt_surface(d)
    old = cas["prompt_surface"]
    diff = [k for k in sorted(set(cur) | set(old)) if cur.get(k) != old.get(k)]
    print(p, "fp_match=", cas["fingerprint"] == ec.fingerprint(d), "diff keys:", diff)
