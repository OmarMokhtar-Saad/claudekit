import sys, os
sys.path.insert(0, os.environ["M"] + "/src")
import claudekit
from claudekit.security.command_validator import CommandValidator
assert claudekit.__file__.startswith(os.environ["M"]), claudekit.__file__
v = CommandValidator(safe_mode=False)
cmds = [
 "git restore g", "git restore --staged f && git restore g",
 "git clone https://user:pass@host/r.git", "git clone \\\nhttps://user:pass@host/r.git",
 "git push origin --delete main", "git push origin :main", "git push origin -d master", "git push -f origin main",
 "git push origin --delete feature-x",
]
for c in cmds:
    ok, why = v.validate(c)
    print("A" if ok else "B", repr(c), "|", why[:70] if not ok else "")
