"""Time CommandValidator.validate on keyword-repeating inputs. argv[1] = src root (copy)."""
import sys, time
sys.path.insert(0, sys.argv[1] + "/src")
from claudekit.security.command_validator import CommandValidator
import claudekit
assert claudekit.__file__.startswith(sys.argv[1]), claudekit.__file__
v = CommandValidator(safe_mode=False)
kws = ["git ", "git reset ", "git clean ", "git checkout ", "git stash ", "git push ", "git branch ",
       "git -c ", "git config ", "git rebase ", "git submodule ", "git restore ", "git switch ",
       "git commit -m ", "git remote add x ", "git clone ", "git push https://u:p@",
       "python -c ", "python3 ", "node -e ", "find . ", "find . -exec ", "docker run ", "docker ",
       "kubectl ", "kubectl delete ", "npm ", "npm publish ", "echo > ", "tee ", "cat >> ", ">a>", "> ~/.ssh/",
       "x=1 ", "$( ", "`", "'a' ", '"a" ', "<<EOF\n", "cat <<'EOF'\n", "echo a;", "a && ", "a | ", "ls\n",
       "\\\n", "--force ", "-c ", "main ", "https://", "https://user:pass@h/ ", "git remote set-url origin "]
T = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
rows = []
for kw in kws:
    ts = []
    for n in (500, 2000):
        s = kw * n
        t = time.time()
        try:
            v.validate(s)
        except Exception as e:
            r = "EXC " + type(e).__name__
        ts.append(time.time() - t)
    ratio = ts[1] / max(ts[0], 1e-6)
    flag = "SLOW" if ts[1] > T else ""
    print(f"{kw!r:34} n500={ts[0]:.3f}s n2000={ts[1]:.3f}s ratio={ratio:.1f} {flag}")
