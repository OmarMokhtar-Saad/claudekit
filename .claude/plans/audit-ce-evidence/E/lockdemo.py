import os,subprocess,sys,time
repo=sys.argv[1]
lock=os.path.join(repo,".git","index.lock")
os.system("find %s -path %s/.git -prune -o -type f -exec touch {} +"%(repo,repo))
p=subprocess.Popen("git -C %s status --porcelain | head -1"%repo,shell=True,stdout=subprocess.DEVNULL)
seen=0
while p.poll() is None:
    if os.path.exists(lock): seen+=1
    time.sleep(0.0005)
print("polls_seeing_index.lock:",seen, "left_behind:",os.path.exists(lock))
