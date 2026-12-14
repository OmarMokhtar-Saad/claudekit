#!/usr/bin/env python3
"""review-risk.py - advisory risk classifier, round budget and lens rotation for /code-review.

  review-risk.py classify (--range A..B | --plan P) [--risk low|medium|high] [--json]
      Print `RISK: <level> (<reasons>)` and `BUDGET: min <m> max <n>` (or one JSON object).
      Exit 0 always on success (advisory, never blocks); exit 2 + one `ERROR:` line on bad input.
  review-risk.py lens --range A..B --round N
      Print the lens for round N, or `NO-LENS` (exit 3) when none is left or N is past the max.
  review-risk.py prompt --lens NAME --range A..B
      Print the lens prompt (lens, mandate, range). It takes no findings: a later reviewer
      never sees an earlier reviewer's findings.

Lenses are defined once in .claude/agents/_shared/reviewer-reference.md (`- lens:<name> - ...`).
State: .claude/hooks/.state/review-risk.json (temp file + rename). stdlib only, py3.9.
"""
import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

LEVELS = ("low", "medium", "high")
BUDGETS = {"low": (1, 2), "medium": (1, 3), "high": (2, 3)}
LENS_ORDER = ("correctness", "regression", "security", "operator")
STATE_REL = os.path.join(".claude", "hooks", ".state", "review-risk.json")
REFERENCE = Path(__file__).resolve().parents[2] / "agents" / "_shared" / "reviewer-reference.md"
LENS_LINE = re.compile(r"^- lens:(\w+)\s+\S\s+(.+)$")
KEYWORDS = re.compile(r"password|secret|token|chmod|sudo|allowedTools|dangerously", re.I)
HARD = ("*/migrations/*", "install.sh", "*/install.sh", "*schema*.json")
SENSITIVE = (".claude/hooks/*", ".claude/settings*", ".claude/agents/*", "src/claudekit/security/*")
CONTRACT = ("src/claudekit/cli/*", "pyproject.toml", ".claude/skills-registry.json",
            ".claude/model-policy.json")
DOCS = ("*.md", "docs/*", ".ai/*", ".claude/plans/*")
CAP_NOTE = "NOTE: rounds 4-5 only if the owner raises CK_REVIEW_ROUND_CAP."


class InputError(Exception):
    pass


def _match(path, patterns):
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch("/" + path, p) for p in patterns)


def _git(*args):
    proc = subprocess.run(("git",) + args, capture_output=True, text=True)
    if proc.returncode != 0:
        raise InputError("git %s failed: %s" % (args[0], proc.stderr.strip()[:200]))
    return proc.stdout


def read_range(rng):
    if not rng or rng.startswith("-"):
        raise InputError("bad range %r" % rng)
    files = []
    for line in _git("diff", "--name-status", rng, "--").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            files.append((parts[-1], parts[0][:1] == "D"))
    added = [ln[1:] for ln in _git("diff", "-U0", rng, "--").splitlines()
             if ln.startswith("+") and not ln.startswith("+++")]
    return files, added


def read_plan(path):
    try:
        text = Path(path).read_text()
    except OSError as exc:
        raise InputError("cannot read plan %s: %s" % (path, exc))
    files = []
    for line in text.splitlines():
        if line.startswith("Files:"):
            for item in line[len("Files:"):].split(","):
                item = item.strip()
                if item:
                    deleted = item.endswith("(delete)")
                    files.append((item.replace("(delete)", "").strip(), deleted))
            return files, None
    raise InputError("no Files: line in %s" % path)


def signals_for(files, added):
    sig = []
    paths = [p for p, _ in files]
    if any(d for _, d in files):
        sig.append("delete")
    if any(_match(p, HARD) for p in paths):
        sig.append("hard-path")
    if any(_match(p, SENSITIVE) for p in paths):
        sig.append("sensitive-path")
    if any(_match(p, CONTRACT) for p in paths):
        sig.append("contract-path")
    if added and any(KEYWORDS.search(ln) for ln in added):
        sig.append("keywords")
    if len(paths) >= 15:
        sig.append("size-large")
    elif len(paths) >= 8:
        sig.append("size")
    source = [p for p in paths if not _match(p, DOCS)]
    has_tests = any(p.startswith("tests/") or os.path.basename(p).startswith("test_")
                    for p in paths)
    if source and not has_tests:
        sig.append("no-tests")
    return sig


def level_for(signals, empty=False):
    if empty:
        return "low"
    forcing = {"delete", "hard-path", "size-large"} & set(signals)
    mediums = {"sensitive-path", "contract-path", "keywords", "size"} & set(signals)
    idx = 2 if forcing else (2 if len(mediums) >= 2 else (1 if mediums else 0))
    if "no-tests" in signals:
        idx = min(2, idx + 1)
    return LEVELS[idx]


def classify(files, added, owner_risk=None):
    sigs = signals_for(files, added)
    computed = level_for(sigs, empty=not files)
    risk = owner_risk or computed
    lo, hi = BUDGETS[risk]
    return {"risk": risk, "reasons": sigs or ["no risk signals"], "signals": sigs,
            "budget": {"min": lo, "max": hi},
            "source": "owner-flag" if owner_risk else "computed",
            "downgraded": LEVELS.index(risk) < LEVELS.index(computed), "computed": computed}


def state_path():
    return os.path.join(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(), STATE_REL)


def load_state():
    try:
        with open(state_path()) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state):
    path = state_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(state, fh, indent=1)
        os.replace(tmp, path)
    except OSError as exc:
        sys.stderr.write("review-risk: state not saved: %s\n" % exc)


def record(key, result):
    state = load_state()
    used = state.get(key, {}).get("lenses_used", [])
    state[key] = {"risk": result["risk"], "budget": result["budget"],
                  "reasons": result["reasons"], "lenses_used": used}
    save_state(state)


def load_lenses():
    lenses = {}
    try:
        for line in REFERENCE.read_text().splitlines():
            m = LENS_LINE.match(line)
            if m:
                lenses[m.group(1)] = m.group(2).strip()
    except OSError as exc:
        raise InputError("cannot read %s: %s" % (REFERENCE, exc))
    return lenses


def first_round_lens(signals):
    if {"keywords", "sensitive-path"} & set(signals):
        return "security"
    if {"delete", "hard-path", "contract-path", "no-tests"} & set(signals):
        return "regression"
    return "correctness"


def cmd_classify(args):
    if bool(args.range) == bool(args.plan):
        raise InputError("give exactly one of --range or --plan")
    files, added = read_range(args.range) if args.range else read_plan(args.plan)
    result = classify(files, added, args.risk)
    record(args.range or args.plan, result)
    if args.json:
        print(json.dumps({k: v for k, v in result.items() if k != "computed"}))
        return 0
    print("RISK: %s (%s)" % (result["risk"], ", ".join(result["reasons"])))
    print("BUDGET: min %d max %d" % (result["budget"]["min"], result["budget"]["max"]))
    if result["downgraded"]:
        print("NOTE: risk downgraded from %s by --risk" % result["computed"])
    if result["risk"] == "high":
        print(CAP_NOTE)
    return 0


def cmd_lens(args):
    files, added = read_range(args.range)
    state = load_state()
    entry = state.get(args.range) or {}
    budget_max = entry.get("budget", {}).get("max") or BUDGETS[classify(files, added)["risk"]][1]
    used = list(entry.get("lenses_used", []))[:max(args.round - 1, 0)]
    if args.round < 1 or args.round > budget_max:
        print("NO-LENS")
        return 3
    if args.round == 1:
        lens = first_round_lens(signals_for(files, added))
    else:
        left = [n for n in LENS_ORDER if n not in used]
        if not left:
            print("NO-LENS")
            return 3
        lens = left[0]
    entry = dict(entry, lenses_used=used + [lens])
    state[args.range] = entry
    save_state(state)
    print(lens)
    return 0


def cmd_prompt(args):
    if not args.range or args.range.startswith("-"):
        raise InputError("bad range %r" % args.range)
    lenses = load_lenses()
    if args.lens not in lenses:
        raise InputError("unknown lens %r (known: %s)" % (args.lens, ", ".join(sorted(lenses))))
    print("lens: %s\nmandate: %s\nrange: %s" % (args.lens, lenses[args.lens], args.range))
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="review-risk.py", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classify")
    c.add_argument("--range")
    c.add_argument("--plan")
    c.add_argument("--risk", choices=LEVELS)
    c.add_argument("--json", action="store_true")
    ln = sub.add_parser("lens")
    ln.add_argument("--range", required=True)
    ln.add_argument("--round", type=int, required=True)
    p = sub.add_parser("prompt")
    p.add_argument("--lens", required=True)
    p.add_argument("--range", required=True)
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    handlers = {"classify": cmd_classify, "lens": cmd_lens, "prompt": cmd_prompt}
    try:
        return handlers[args.cmd](args)
    except InputError as exc:
        sys.stderr.write("ERROR: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
