import os, sys, stat, multiprocessing, tempfile, shutil
D = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D"
sys.dont_write_bytecode = True
sys.path.insert(0, D + "/fresh/.claude/operations/scripts")
import atomic_io as a
print("atomic_io:", a.__file__)
W = D + "/r3/aio"
shutil.rmtree(W, ignore_errors=True)
os.makedirs(W)
os.environ["TMPDIR"] = W + "/tmpdir"
os.makedirs(os.environ["TMPDIR"])
tempfile.tempdir = None


def mode(p):
    return oct(stat.S_IMODE(os.stat(p).st_mode))


def r(label, fn):
    try:
        out = fn()
        print(f"[{label}] ok -> {out}")
    except BaseException as e:  # noqa
        print(f"[{label}] {type(e).__name__}: {e}")


def leftovers(d):
    return sorted(f for f in os.listdir(d) if f.endswith(".tmp"))


# 1 CRLF round trip
p = W + "/crlf.txt"
open(p, "wb").write(b"a\r\nb\r\n")
a.atomic_write_text(p, "a\r\nb\r\nc\r\n")
print("1 crlf bytes:", open(p, "rb").read())
a.locked_update(p, lambda t: t.replace("b", "B"))
print("1b locked_update keeps CRLF:", open(p, "rb").read())
# 2 symlink -> existing target
os.makedirs(W + "/real")
open(W + "/real/t.txt", "w").write("old")
os.symlink(W + "/real/t.txt", W + "/link.txt")
a.atomic_write_text(W + "/link.txt", "new")
print("2 link still symlink:", os.path.islink(W + "/link.txt"), "target:", open(W + "/real/t.txt").read())
# 3 dangling symlink, dir exists / dir missing
os.symlink(W + "/real/none.txt", W + "/dang.txt")
a.atomic_write_text(W + "/dang.txt", "created")
print("3 dangling created target:", os.path.exists(W + "/real/none.txt"), "link kept:", os.path.islink(W + "/dang.txt"))
os.symlink(W + "/nodir/x.txt", W + "/dang2.txt")
r("3b dangling dir missing", lambda: a.atomic_write_text(W + "/dang2.txt", "z"))
# 4 symlink loop
os.symlink(W + "/loopb", W + "/loopa"); os.symlink(W + "/loopa", W + "/loopb")
r("4 symlink loop", lambda: a.atomic_write_text(W + "/loopa", "z"))
# 5 read-only dir
os.makedirs(W + "/ro"); open(W + "/ro/f.txt", "w").write("keep"); os.chmod(W + "/ro", 0o555)
r("5 ro dir existing file", lambda: a.atomic_write_text(W + "/ro/f.txt", "new"))
print("5 content kept:", open(W + "/ro/f.txt").read(), "leftovers:", leftovers(W + "/ro"))
r("5b locked_update in ro dir", lambda: a.locked_update(W + "/ro/f.txt", lambda t: "x"))
os.chmod(W + "/ro", 0o755)
# 6 target is a directory
os.makedirs(W + "/adir")
r("6 target is dir", lambda: a.atomic_write_text(W + "/adir", "z"))
print("6 leftovers:", leftovers(W))
# 7 modes
old = os.umask(0)
a.atomic_write_text(W + "/new644.txt", "x"); a.atomic_write_text(W + "/sec.txt", "x", secret=True)
print("7 new:", mode(W + "/new644.txt"), "secret:", mode(W + "/sec.txt"))
os.chmod(W + "/new644.txt", 0o755); a.atomic_write_text(W + "/new644.txt", "y"); print("7b existing mode kept:", mode(W + "/new644.txt"))
os.chmod(W + "/new644.txt", 0o444); a.atomic_write_text(W + "/new644.txt", "z"); print("7c read-only file overwritten, mode:", mode(W + "/new644.txt"), open(W + "/new644.txt").read())
os.chmod(W + "/new644.txt", 0o4755); a.atomic_write_text(W + "/new644.txt", "z2"); print("7d setuid kept:", mode(W + "/new644.txt"))
os.umask(old)
# 8 concurrent writers
c = W + "/counter.txt"; open(c, "w").write("0")


def worker(n):
    for _ in range(n):
        a.locked_update(c, lambda t: str(int(t) + 1), timeout=60)


if __name__ == "__main__":
    ps = [multiprocessing.get_context('fork').Process(target=worker, args=(25,)) for _ in range(8)]
    [p_.start() for p_ in ps]; [p_.join() for p_ in ps]
    print("8 counter (want 200):", open(c).read(), "exit codes:", [p_.exitcode for p_ in ps], "leftover tmp:", leftovers(W))
    # 8b without lock: plain atomic read-modify-write loses updates (expected, shows lock matters)
    # 9 timeout when lock held
    import fcntl
    held = os.open(a._lock_path(c), os.O_RDWR | os.O_CREAT, 0o600); fcntl.flock(held, fcntl.LOCK_EX)
    r("9 busy lock timeout", lambda: a.locked_update(c, lambda t: "9", timeout=0.3))
    os.close(held)
    # 10 fn raising / fn returns None
    r("10 fn raises", lambda: a.locked_update(c, lambda t: 1 / 0))
    print("10 returns False when None:", a.locked_update(c, lambda t: None), "content:", open(c).read())
    # 11 lock file squatted by symlink (O_NOFOLLOW)
    lp = a._lock_path(W + "/squat.txt"); os.symlink(W + "/real/t.txt", lp)
    r("11 lock path is symlink", lambda: a.locked_update(W + "/squat.txt", lambda t: "s"))
    os.unlink(lp)
    # 12 lock path owned by other user / unwritable
    lp2 = a._lock_path(W + "/ownerx.txt"); open(lp2, "w").close(); os.chmod(lp2, 0o000)
    r("12 lock file mode 000 (stand-in for other user's lock)", lambda: a.locked_update(W + "/ownerx.txt", lambda t: "s"))
    os.chmod(lp2, 0o600)
    # 13 non-UTF-8 existing file
    open(W + "/bin.txt", "wb").write(b"\xff\xfe")
    r("13 locked_update on non-UTF-8", lambda: a.locked_update(W + "/bin.txt", lambda t: "x"))
    print("final leftovers:", leftovers(W), os.listdir(os.environ["TMPDIR"]))
