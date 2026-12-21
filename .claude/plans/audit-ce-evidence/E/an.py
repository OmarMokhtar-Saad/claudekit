import json,sys,collections
R="/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/E"
S={}
for l in open(R+"/trace.json",errors="replace"):
    try: e=json.loads(l)
    except Exception: continue
    s=S.setdefault(e["sid"],{})
    ev=e["event"]
    if ev=="start": s["argv"]=e.get("argv")
    elif ev=="def_repo": s["wt"]=e.get("worktree")
    elif ev=="cmd_name": s["cmd"]=e.get("name")
    elif ev=="cmd_ancestry": s["anc"]=e.get("ancestry")
    elif ev=="exit": s["code"]=e.get("code")
print(len(S))
c=collections.Counter()
for sid,s in S.items():
    wt=s.get("wt") or "NONE"
    if "/T/" in wt or "/pytest-of" in wt or "/var/folders" in wt: k="tmp"
    elif wt.startswith(R+"/src"): k="SRC"
    elif wt.startswith(R): k="ROOT:"+wt[len(R):][:30]
    else: k="other:"+wt[:60]
    c[k]+=1
for k,v in c.most_common(20): print(v,k)
print("---SRC non-readonly cmds")
cc=collections.Counter()
for sid,s in S.items():
    wt=s.get("wt") or ""
    if wt.startswith(R+"/src") :
        cc[(s.get("cmd"),)]+=1
print(cc.most_common(30))
print("---SRC argv")
a=collections.Counter()
for sid,s in S.items():
    wt=s.get("wt") or ""
    if wt.startswith(R+"/src"):
        a[(wt[len(R):], " ".join(s.get("argv") or [])[:110], " < ".join(s.get("anc") or [])[:40])]+=1
for k,v in a.most_common(25): print(v,k)
print("---NONE")
a=collections.Counter()
for sid,s in S.items():
    if not s.get("wt"):
        a[" ".join(s.get("argv") or [])[:100]]+=1
for k,v in a.most_common(15): print(v,k)
print("---ROOT ck-dayone/ck-ignored cmds")
a=collections.Counter()
for sid,s in S.items():
    wt=s.get("wt") or ""
    if wt.startswith(R) and not wt.startswith(R+"/src"):
        a[(s.get("cmd"),)]+=1
print(a.most_common(10))
