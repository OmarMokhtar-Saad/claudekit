"""usage: val_probe.py <srcroot> <caseset>. Prints verdict per command (A=allowed, B=blocked)."""
import sys
sys.path.insert(0, sys.argv[1] + "/src")
from claudekit.security.command_validator import CommandValidator
import claudekit
assert claudekit.__file__.startswith(sys.argv[1]), claudekit.__file__
v = CommandValidator(safe_mode=False)
S = {
"cred": [
 "git remote add origin https://user:pass@example.com/r.git",
 "git clone https://ghp_abcdef123456@github.com/o/r.git",
 "git clone https://user@github.com/o/r.git",
 "git clone https://example.com/o/r.git",
 'git clone "https://user:$TOKEN@host/r.git"',
 "git clone https://user:\\\n pass@host/r.git",
 "git clone \\\nhttps://user:pass@host/r.git",
 "git\\\n clone https://user:pass@host/r.git",
 "git subtree add --prefix=x https://u:p@host/r.git main",
 "git archive --remote=https://u:p@host/r.git HEAD",
 "git bundle create x https://u:p@host/r.git",
 "git -c http.extraHeader='Authorization: Basic abc' clone https://host/r.git",
 "git clone ssh://user:pass@host/r.git",
 "git remote set-url origin https://oauth2:abc123@gitlab.com/o/r.git",
 "git remote set-url origin https://oauth2:@gitlab.com/o/r.git",
 "git clone https://user:pa/ss@host/r.git",
 "git clone https://user:p@ss@host/r.git",
 "git clone HTTPS://user:pass@host/r.git",
 "git clone 'https://user:pass@host/r.git'",
 "git commit -m 'docs: git remote add origin https://user:pass@host/r.git'",
 "echo 'git clone https://user:pass@host/r.git' > README.md",
 "cat <<'EOF' > doc.md\ngit clone https://user:pass@host/r.git\nEOF",
 "grep -r 'https://user:pass@' .",
 "curl https://user:pass@host/x",
 "x='https://user:pass@h/r.git'; git clone $x",
 "url=https://user:pass@h/r.git git clone $url",
 "GIT_ASKPASS=x git clone https://user:pass@host/r.git",
 "/usr/bin/git clone https://user:pass@host/r.git",
 "command git clone https://user:pass@host/r.git",
 "git\tclone https://user:pass@host/r.git",
 "git clone https://user:pass@host/r.git",
 "git  push https://x-access-token:abc@github.com/o/r.git HEAD",
 "git pull https://sk-abc123@host/x",
 "git fetch https://AKIAABCDEF@host/x",
 "git ls-remote https://xoxb-123@host",
 "git config remote.origin.url https://u:p@h/x",
 "git config --global url.https://u:p@h/.insteadOf https://h/",
 "git credential approve",
 "git remote add o https://user:pass@h/x && echo ok",
 "git remote add o http://user:pass@h/x",
 "git remote add o ftp://user:pass@h/x",
 "git remote add o git://user:pass@h/x",
 "git remote add o https://user:pass@h:8443/x",
 "git remote add o https://user:pass@[::1]/x",
],
"lin": [  # linear-row semantic equivalence spot checks (expect B)
 "git reset --hard", "git reset HEAD~1 --hard", "git reset\n--hard", "git status && git reset --hard",
 "git clean -fd", "git clean -n", "git checkout -- f", "git checkout .", "git checkout -f main",
 "git stash drop", "git stash clear", "git stash pop", "git push --force origin main",
 "git push -f origin master", "git push origin +main", "git push origin :main",
 "git push --force-with-lease origin main", "git push origin main --force",
 "git branch -D main", "git branch --delete --force main", "git branch -d main",
 "git branch -D feature", "git branch -D refs/heads/main", "git branch --force --delete master",
 "git push -fu origin main", "git push origin HEAD:main --force", "git push origin refs/heads/main -f",
 "echo x > ~/.ssh/authorized_keys", "echo x >> ~/.ssh/config", "tee ~/.aws/credentials",
 "kubectl delete ns prod", "kubectl delete namespace prod", "kubectl delete pod x",
 "npm publish", "npm publish --dry-run", "docker run --privileged x", "docker run -v /:/h x",
 "python -c 'import shutil; shutil.rmtree(\"x\")'", "python3 -c 'import os; os.remove(1)'",
 "node -e 'require(\"fs\").rmSync(\"x\")'", "find . -delete", "find . -exec rm {} \\;", "find . -ok rm {} \\;",
 "git restore f", "git restore --staged f", "git restore --staged --worktree f", "git restore -SW f",
 "git restore -W f", "git restore --source=HEAD~1 f", "git restore --staged f && git restore g",
 "git -c core.pager=x log", "git config core.editor vim", "git config --get core.editor",
 "git rebase -x ls", "git rebase --exec ls", "git submodule foreach ls", "git diff --ext-diff",
 "git switch -f x", "git switch --discard-changes x",
],
"lin_ok": [  # expect A
 "git status", "git log --oneline", "git diff", "git stash", "git stash pop", "git push origin feature",
 "git branch -d feature", "git checkout main", "git checkout -b x", "git restore --staged f",
 "git reset HEAD f", "git clean -n", "npm publish --dry-run", "git commit -m 'reset --hard is bad'",
 "echo 'git reset --hard'", "git log --grep='git reset --hard'",
],
}
sel = sys.argv[2:] or list(S)
for name in sel:
    print("##", name)
    for c in S[name]:
        ok, why = v.validate(c)
        print(("A" if ok else "B"), repr(c)[:110], "|", why[:70] if not ok else "")
