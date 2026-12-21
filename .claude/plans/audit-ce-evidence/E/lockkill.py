import os,subprocess,sys,time,signal
repo=sys.argv[1]; lock=repo+"/.git/index.lock"
left=0
for i in range(30):
    os.system("find %s -path %s/.git -prune -o -type f -exec touch {} +"%(repo,repo))
    p=subprocess.Popen(["git","-C",repo,"status","--porcelain"],stdout=subprocess.DEVNULL)
    while p.poll() is None:
        if os.path.exists(lock): p.send_signal(signal.SIGKILL); break
        time.sleep(0.0002)
    p.wait()
    if os.path.exists(lock):
        left+=1; print("stale index.lock size",os.path.getsize(lock)); os.remove(lock)
        if left>=2: break
print("stale_locks_produced:",left)
