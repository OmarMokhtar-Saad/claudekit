import json,subprocess,sys,os,tempfile
H=sys.argv[1]
E=json.dumps({"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"e1","name":"Edit","input":{"file_path":"/p/a.py"}}]}})
for name,extra in (("edit only",[]),("edit + 100k-nested line",["["*100000+"]"*100000])):
    d=tempfile.mkdtemp();p=d+"/t.jsonl";open(p,"w").write("\n".join([E]+extra)+"\n")
    r=subprocess.run([sys.executable,H],input=json.dumps({"transcript_path":p,"session_id":"s"}),env=dict(os.environ,ECC_HOOK_PROFILE="standard"),capture_output=True,text=True)
    print(name,"rc=",r.returncode)
