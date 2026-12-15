"""The linear rows in DANGEROUS_PATTERNS give the same verdicts as the rows they replaced.

Fifteen rows were quadratic or cubic on repeated keywords: `"python -c " * 2000` held the
guard for two minutes. `REPLACED` keeps each old regex verbatim as the reference. Both
sides are searched with `re.search` and no flags, which is how `CommandValidator` uses them.
"""

import random
import re
import time

import pytest

from claudekit.security.command_validator import DANGEROUS_PATTERNS

CURRENT = {label: pattern for pattern, label in DANGEROUS_PATTERNS}

GLUE = [" ", " ", " ", "\n", ";", "|", "&", "a", ".", "-", "x", "\t", "/"]
FIND = ["find", "-delete", "-ok", "-okdir", "find ", " -delete", " -ok"]
GIT = ["git", "reset", "--hard", "clean", "-f", "-xf", "--force", "checkout", "--", " -- ",
       ".", " .", "stash", "drop", "clear"]
PUSH = ["git", "push", " --force", " -f", " +", "main", "master", "refs/heads/", ":", "+",
        "-lease", "f"]
BRANCH = ["git", "branch", " -D", " -dD", " --delete", "--force", " --force", "main",
          "master", ":", "--delete"]
WRITE = [">", ">>", "tee", "-a", "-a ", ".ssh/", ".aws/", "~/", "authorized_keys", "~/.ssh/"]
KUBE = ["kubectl", "delete", " ns", " namespace", " namespaces", "/"]
NPM = ["npm", "publish", "--dry-run", "npm ", " publish", "--dry-run "]
PY = ["python", "3", "3.1", " -c ", "-c", "rmtree", "os.remove", ".unlink(", "python3 "]
NODE = ["node", " -e ", "-e", "rmSync", "fs.rm", "node "]

# (label, words for random strings, common prefix, the old regex verbatim)
REPLACED = [
    ("find -delete", FIND, "",
     r'\bfind\b[^;&|]*\s-delete\b'),
    ("find -ok", FIND, "",
     r'\bfind\b[^;&|]*\s-ok(?:dir)?\b'),
    ("git reset --hard discards uncommitted work", GIT, "git reset",
     r'\bgit\b[^;&|]*\breset\b[^;&|]*--hard\b'),
    ("git clean -f deletes untracked files", GIT, "git clean",
     r'\bgit\b[^;&|]*\bclean\b[^;&|]*(?:\s-[a-zA-Z]*f|\s--force\b)'),
    ("git checkout -- overwrites uncommitted work", GIT, "git checkout",
     r'\bgit\b[^;&|]*\bcheckout\b[^;&|]*\s--\s'),
    ("git checkout . overwrites uncommitted work", GIT, "git checkout",
     r'\bgit\b[^;&|]*\bcheckout\b\s+\.(?:\s|$)'),
    ("git stash drop/clear destroys stashes", GIT, "git stash",
     r'\bgit\b[^;&|]*\bstash\b[^;&|]*\b(?:drop|clear)\b'),
    ("force push to main/master", PUSH, "git push",
     r'\bgit\b[^;&|]*\bpush\b(?=[^;&|]*(?:\s--force(?![-\w])|\s-[a-zA-Z]*f[a-zA-Z]*(?=\s|$)'
     r'|\s\+\S))[^;&|]*(?:^|[\s:+])(?:refs/heads/)?(?:main|master)(?=$|[\s;&|])'),
    ("write into ~/.ssh or ~/.aws", WRITE, "",
     r'(?:>>?|\btee\b)\s*(?:-a\s+)?\S*\.(?:ssh|aws)/'),
    ("write to authorized_keys", WRITE, "",
     r'(?:>>?|\btee\b)[^;&|]*authorized_keys'),
    ("kubectl delete namespace", KUBE, "kubectl delete",
     r'\bkubectl\b[^;&|]*\bdelete\b[^;&|]*\s(?:ns|namespaces?)(?:\s|/|$)'),
    ("npm publish", NPM, "",
     r'(?:^|[;&|]\s*)npm\b[^;&|]*\bpublish\b(?![^;&|]*--dry-run)'),
    ("python -c destructive body", PY, "",
     r'\bpython[0-9.]*\b.*\s-c\s.*(?:rmtree|os\.remove|os\.unlink|\.unlink\()'),
    ("node -e destructive body", NODE, "",
     r'\bnode\b.*\s-e\s.*(?:rmSync|rmdirSync|unlinkSync|fs\.rm\b)'),
    ("delete main/master branch", BRANCH, "git branch",
     r'\bgit\b[^;&|]*\bbranch\b[^;&|]*\s(?:-[a-zA-Z]*D\b|--delete\b[^;&|]*--force\b|--force'
     r'\b[^;&|]*--delete\b)[^;&|]*(?:^|[\s:+])(?:refs/heads/)?(?:main|master)(?=$|[\s;&|])'),
]
OLD = {label: pattern for label, _, _, pattern in REPLACED}


@pytest.mark.parametrize("label,words,prefix,old", REPLACED, ids=[r[0] for r in REPLACED])
def test_random_commands_keep_their_verdict(label, words, prefix, old):
    rng = random.Random(20261214)
    old_rx, new_rx = re.compile(old), re.compile(CURRENT[label])
    pieces = words * 2 + GLUE
    heads = ["", prefix, prefix, prefix + " x "]
    matched = 0
    for _ in range(20000):
        text = rng.choice(heads) + "".join(rng.choices(pieces, k=rng.randint(1, 14)))
        expected = bool(old_rx.search(text))
        matched += expected
        assert bool(new_rx.search(text)) == expected, repr(text)
    assert matched >= 100, f"only {matched} random strings matched: the check proves little"


# Each string broke a draft of the rewrite, or is a shape the rewrite must handle on purpose.
EDGE_CASES = [
    # The FIRST checkout is not the one followed by the dot.
    ("git checkout . overwrites uncommitted work", "git checkout x checkout . ", True),
    ("git checkout . overwrites uncommitted work", "git checkout x .", False),
    # The LAST `>` before the space is the one that counts.
    ("write into ~/.ssh or ~/.aws", ">a>  ~/.ssh/x", True),
    ("write into ~/.ssh or ~/.aws", "echo x > a ~/.ssh/x", False),
    ("npm publish", "npm publish --dry-run; npm publish", True),
    ("npm publish", "npm publish publish --dry-run", False),
    # `\s` can be the newline although `.` cannot.
    ("python -c destructive body", "python3 -c -c\nrmtree", True),
    ("python -c destructive body", "python3 -c x \n-c rmtree", True),
    ("python -c destructive body", "python3 -c x\nrmtree", False),
    ("node -e destructive body", "node -e -e\nrmSync", True),
    ("node -e destructive body", "node -e x \n-e rmSync", True),
    ("node -e destructive body", "node -e x\nrmSync", False),
    # A separator ends the segment.
    ("find -delete", "find .; x -delete", False),
    ("find -delete", "x; find . -delete", True),
]


@pytest.mark.parametrize("label,text,expected", EDGE_CASES)
def test_edge_case_verdicts(label, text, expected):
    assert bool(re.search(OLD[label], text)) is expected, "the old row disagrees: bad case"
    assert bool(re.search(CURRENT[label], text)) is expected


# (label, head, repeated unit, tail, repeats). Every one makes the OLD row super-linear.
HARD = [
    ("find -delete", "", "find ", "", 500),
    ("find -ok", "", "find ", "", 500),
    ("git reset --hard discards uncommitted work", "", "git ", "", 500),
    ("git reset --hard discards uncommitted work", "git ", "reset ", "", 500),
    ("git clean -f deletes untracked files", "", "git ", "", 500),
    ("git clean -f deletes untracked files", "git ", "clean ", "", 500),
    ("git checkout -- overwrites uncommitted work", "", "git ", "", 500),
    ("git checkout -- overwrites uncommitted work", "git ", "checkout ", "", 500),
    ("git checkout . overwrites uncommitted work", "", "git ", "", 500),
    ("git stash drop/clear destroys stashes", "", "git ", "", 500),
    ("git stash drop/clear destroys stashes", "git ", "stash ", "", 500),
    ("force push to main/master", "", "git ", "", 500),
    ("force push to main/master", "git ", "push ", "", 500),
    ("force push to main/master", "git ", "push ", "-f", 500),
    ("write into ~/.ssh or ~/.aws", "", ">", "", 1500),
    ("write into ~/.ssh or ~/.aws", "", ">a", "", 1500),
    ("write to authorized_keys", "", "> ", "", 1000),
    ("write to authorized_keys", "", "tee ", "", 1000),
    ("kubectl delete namespace", "", "kubectl ", "", 500),
    ("kubectl delete namespace", "kubectl ", "delete ", "", 500),
    ("npm publish", "npm ", "publish ", "--dry-run", 500),
    ("python -c destructive body", "", "python -c ", "", 60),
    ("python -c destructive body", "", "python ", "", 500),
    ("python -c destructive body", "python ", "-c ", "", 500),
    ("node -e destructive body", "", "node -e ", "", 60),
    ("node -e destructive body", "", "node ", "", 500),
    ("node -e destructive body", "node ", "-e ", "", 500),
    ("delete main/master branch", "", "git ", "", 500),
    ("delete main/master branch", "git ", "branch ", "", 500),
    ("delete main/master branch", "git branch ", "-D ", "", 60),
    ("delete main/master branch", "git branch ", "--delete --force ", "", 60),
    ("delete main/master on a remote", "", "git ", "", 500),
    ("delete main/master on a remote", "git ", "push ", "", 500),
    ("delete main/master on a remote", "git push ", "-d ", "", 500),
    ("delete main/master on a remote", "git push ", " :", "", 500),
]


def _cpu_seconds(pattern, text, may_match=False):
    best = float("inf")
    for _ in range(3):
        start = time.process_time()
        found = re.search(pattern, text)
        best = min(best, time.process_time() - start)
        assert may_match or found is None, "a match returns early, so this input would prove nothing"
    return best


def _is_super_linear(pattern, head, unit, tail, repeats, may_match=False):
    """4x the input: linear work takes about 4x as long, quadratic 16x. Under 20 ms is noise."""
    small = _cpu_seconds(pattern, head + unit * repeats + tail, may_match)
    large = _cpu_seconds(pattern, head + unit * repeats * 4 + tail, may_match)
    return large > 0.020 and large > 9 * small


@pytest.mark.serial
@pytest.mark.parametrize("label,head,unit,tail,repeats", HARD)
def test_repeated_keywords_take_linear_time(label, head, unit, tail, repeats):
    assert not _is_super_linear(CURRENT[label], head, unit, tail, repeats)


# Keywords of the rows that were already linear, so a later edit to one of them is timed too.
OTHER_UNITS = ["find . -exec ", "find -fprint ", "docker run ", "docker run -v /home ", "git config ",
               "git -c a ", "git rebase ", "git submodule ", "chmod ", "curl x | ", "os.system ", "dd "]


@pytest.mark.serial
@pytest.mark.parametrize("label", sorted(CURRENT))
def test_every_row_is_linear_on_every_input(label):
    inputs = {row[1:] for row in HARD} | {("", unit, "", 500) for unit in OTHER_UNITS}
    slow = [i for i in sorted(inputs) if _is_super_linear(CURRENT[label], *i, may_match=True)]
    assert slow == []


@pytest.mark.serial
def test_the_timing_check_can_fail():
    """The old `find -delete` row must trip the check, or a green run means nothing."""
    assert _is_super_linear(OLD["find -delete"], "", "find ", "", 500)
