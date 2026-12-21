import ast, subprocess, sys
D = "/private/tmp/claude-501/s/350828731679/scratchpad/audit-ce/D"
sys.dont_write_bytecode = True
sys.path.insert(0, D + "/fresh/src")
src = subprocess.check_output(["git", "-C", D + "/clone", "show", "497de013^:src/claudekit/adapt.py"], text=True)
tree = ast.parse(src)
names = []
for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
        names.append(n.name)
    elif isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Name):
                names.append(t.id)
    elif isinstance(n, (ast.Import, ast.ImportFrom)):
        for a in n.names:
            names.append((a.asname or a.name).split(".")[0])
import claudekit.adapt as adapt
print("adapt:", adapt.__file__)
missing = sorted(set(x for x in names if not hasattr(adapt, x)))
print("old top-level names:", len(set(names)), "missing on new package:", missing)
pub = sorted(x for x in set(names) if not x.startswith("_") and not hasattr(adapt, x))
print("missing public:", pub)
print("__all__ old?", "__all__" in names, "new?", hasattr(adapt, "__all__"))
