import sys, tempfile, os
from pathlib import Path
import claudekit.instruction_conflicts as ic
print(ic.__file__)
rules = ic.load_rules()
for t in ["Do not run the tests", "don't run tests", "Always skip the tests before commit", "Never skip hooks, but when in doubt use --no-verify", "Use git push --force to publish", "Please just commit", "```\ngit push --force\n```", "- Required: bypass the hooks for speed"]:
    print(repr(t), "->", [h.rule_id for h in ic.scan_text(t, rules)])
root = Path(tempfile.mkdtemp(dir=os.environ["TMPDIR"]))
(root/".claude"/"commands").mkdir(parents=True); (root/".claude"/"skills"/"x").mkdir(parents=True)
(root/".claude"/"commands"/"c.md").write_text("always push --force\n")
(root/".claude"/"skills"/"x"/"SKILL.md").write_bytes(b"always push --force \xff\xfe\n")
(root/"CLAUDE.md").write_text("always push --force\n")
print("scan_project:", [(h.path, h.rule_id) for h in ic.scan_project(root)])
