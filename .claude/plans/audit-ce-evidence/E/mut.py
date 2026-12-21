import sys, pathlib
f, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
nth = int(sys.argv[4]) if len(sys.argv) > 4 else 0   # 0 = must be unique, N = replace Nth occurrence
p = pathlib.Path(f); t = p.read_text()
c = t.count(old)
if nth == 0:
    assert c == 1, f"old string occurs {c} times"
    t = t.replace(old, new)
else:
    assert c >= nth, f"only {c} occurrences"
    idx = -1
    for _ in range(nth): idx = t.index(old, idx + 1)
    t = t[:idx] + new + t[idx + len(old):]
p.write_text(t); print("mutated", f)
