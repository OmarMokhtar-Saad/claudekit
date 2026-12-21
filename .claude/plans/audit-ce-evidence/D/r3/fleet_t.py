import json, os, shutil, sys, tempfile
D = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D"
sys.dont_write_bytecode = True
sys.path.insert(0, D + "/fresh/.claude/operations/scripts")
import fleet_sync_carry as fc
import fleet_sync_config as cfg
print("fleet_sync_carry:", fc.__file__)
W = D + "/r3/fleet"
shutil.rmtree(W, ignore_errors=True)
os.makedirs(W)
os.environ["TMPDIR"] = W
tempfile.tempdir = None


def proj(name, data):
    d = f"{W}/{name}"
    os.makedirs(d + "/.claude")
    open(d + "/.claude/settings.json", "wb").write(data)
    return d


def run(label, data, dry=False):
    d = proj(label, data)
    try:
        res = fc.carry_autocompact_window(d, 100000, dry)
    except BaseException as e:  # noqa
        print(f"[{label}] RAISED {type(e).__name__}: {str(e)[:90]}")
        return
    out = open(d + "/.claude/settings.json", "rb").read()
    print(f"[{label}] {res[0]}: {res[1][:70]} | after={out[:110]!r}")


run("lf", b'{\n  "a": 1\n}\n')
run("crlf", b'{\r\n  "a": 1\r\n}\r\n')
run("crlf_dry", b'{\r\n  "a": 1\r\n}\r\n', dry=True)
run("mixed", b'{\n  "a": 1,\r\n  "b": 2\r\n}\r\n')
run("oneline", b'{"a":1}')
run("tabs", b'{\n\t"a": 1\n}\n')
run("bom", b'\xef\xbb\xbf{\n  "a": 1\n}\n')
run("empty_obj_ws", b'  { }  \n')
run("nonutf8", b'{"a": "\xff"}')
run("nonutf8_dry", b'{"a": "\xff"}', dry=True)
run("array", b'[1]')
run("emptyfile", b'')
run("nested_key", b'{"x": {"autoCompactWindow": 5}}')
run("lone_cr", b'{\r  "a": 1\r}\r')

# routing
base = ("# agent\n\n" + cfg.ROUTING_ANCHOR + "\n\nrest\n")


def rt(label, data, stacks=("python",), dry=False):
    p = f"{W}/{label}.md"
    open(p, "wb").write(data)
    try:
        res = fc.carry_routing_lines(p, stacks, dry)
    except BaseException as e:  # noqa
        print(f"[{label}] RAISED {type(e).__name__}: {str(e)[:90]}")
        return
    out = open(p, "rb").read()
    st = out.replace(b"\r\n", b"")
    bare = (b"\n" in st) and (b"\r\n" in out)
    print(f"[{label}] {res[0]}: {res[1][:60]} | mixed-endings={bare} len={len(out)}")


rt("rt_lf", base.encode())
rt("rt_crlf", base.replace("\n", "\r\n").encode())
rt("rt_crlf_eof", (("# a\r\n" + cfg.ROUTING_ANCHOR)).encode())
rt("rt_nonutf8", base.encode() + b"\xff")
rt("rt_bom", b"\xef\xbb\xbf" + base.encode())
rt("rt_twice_idem", base.encode())
rt("rt_all_stacks", base.encode(), stacks=("python", "typescript", "java", "kotlin"))
p = f"{W}/rt_twice_idem.md"
print("second pass:", fc.carry_routing_lines(p, ("python",), False))
# directory as settings.json / md
os.makedirs(f"{W}/dirp/.claude/settings.json")
print("settings.json is a dir:", fc.carry_autocompact_window(f"{W}/dirp", 1, False))
