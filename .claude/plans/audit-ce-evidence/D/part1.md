
---
# ROUND 2 (second agent, fresh copy <root>/fresh = git archive 510331b2 + own .git; wrapper <root>/ckf.sh)
Isolation: PYTHONPATH=<root>/fresh/src; `python3 -c "import claudekit;print(claudekit.__file__)"` -> <root>/fresh/src/claudekit/__init__.py (python3 here is 3.14.7; /usr/bin/python3 3.9 used for pytest). Fresh install: HOME=<root>/home, project <root>/pf (rc=0).
## D1-D10 replay from <root>/fresh
- D1 CONFIRMED: `doctor --json` summary {'applicable': 31, 'warned': 4, 'passed': 27} but len(checks)=28 and only 1 warn in checks[] (3 config.json "not configured" warns have no record).
- D2 CONFIRMED: config.json=`[]` -> rc=1 `AttributeError: 'list' object has no attribute 'get'`; `{"project":[]}` same; non-UTF-8 settings.json -> rc=1 `UnicodeDecodeError`. No verdict line.
- D3 CONFIRMED: broken hooks/config.json + empty strict/profile.json -> doctor fix_next "ck update"; `CLAUDEKIT_HOME=<root>/fresh ckf.sh update --yes <proj>` rc=0 "2 locally-modified managed files will be kept", doctor still failed=2. Invalid settings.json: update rc=1 "Installation failed".
- D4 CONFIRMED: `--prereg-lock` threshold NaN -> `locked ...sha256`, record has `"threshold": NaN`.
- D5 CONFIRMED: sample_size 10**30 -> locked rc=0.
- D6 CONFIRMED at function level (+ `--dry-run --trials 2 --k 3` rc=0): eval_stats(n=2,c=1,k=3) -> k:3, pass_at_k=1.0 (clamped to 2), pass_pow_k=0.125 (cubed; k=2 gives 0.25).
- D7 CONFIRMED: `run-evals.py --only` -> IndexError traceback rc=1 (direct script only).
