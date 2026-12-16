#!/usr/bin/env python3
"""flake_triage.py - rerun one test in isolation N times, then call it flake or defect.

  flake_triage.py triage --cmd "<argv_base>" --test ID [--kind --runs --seed --timeout --randomly]
  flake_triage.py quarantine add --test ID --owner NAME --ticket URL --cmd "<argv_base>" [...]
  flake_triage.py quarantine list [--store P --today YYYY-MM-DD]

Verdicts: stable-failure (all runs fail: a defect, use defect-pinning), flake (all pass
or a pass/fail mix), unmeasured (any run unmeasured). Exit 0 flake / 1 stable-failure /
2 unmeasured or usage error. `quarantine add` runs triage itself and records only a
`flake`. Python 3.9, stdlib only.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quarantine_store as qs  # noqa: E402
from outcome_parsers import strip_ansi  # noqa: E402
from tri_state_outcome import classify  # noqa: E402

Run = Callable[[List[str], Dict[str, str], float], Tuple[Optional[int], str]]


def _group_kill(p: "subprocess.Popen[str]") -> None:
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, AttributeError):
        p.kill()


def _install_handlers(p: "subprocess.Popen[str]", fired: List[int]) -> Dict[int, Any]:
    """Temporary SIGTERM/SIGHUP handlers (main thread only): the runner owns its own session,
    so a signal sent to the caller's group would not reach it. A signal that is ignored
    (nohup) or was not set from Python keeps its disposition: no handler is installed."""
    saved: Dict[int, Any] = {}
    if not hasattr(os, "killpg") or threading.current_thread() is not threading.main_thread():
        return saved

    def on_signal(signum: int, _frame: Any) -> None:
        fired.append(signum)
        _group_kill(p)
        signal.signal(signum, saved[signum])
        os.kill(os.getpid(), signum)

    for signum in (signal.SIGTERM, signal.SIGHUP):
        prev = signal.getsignal(signum)
        if prev in (signal.SIG_IGN, None):
            continue
        saved[signum] = prev
        signal.signal(signum, on_signal)
    return saved


def _text(*parts: Any) -> str:
    return "".join(x.decode("utf-8", "replace") if isinstance(x, bytes) else (x or "")
                   for x in parts)


def default_run(argv: List[str], env: Dict[str, str], timeout: float) -> Tuple[Optional[int], str]:
    try:
        p = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, errors="replace", start_new_session=True)
    except OSError as exc:
        return None, str(exc)
    fired: List[int] = []
    saved = _install_handlers(p, fired)
    try:
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            _group_kill(p)
            try:
                out, err = p.communicate(timeout=5)
            except subprocess.TimeoutExpired as exc2:
                return None, _text(exc2.stdout or exc.stdout, exc2.stderr or exc.stderr)
            return None, _text(out, err)
        if fired:  # the handler ran and the caller survived the re-delivered signal
            return None, _text(out, err)
        return p.returncode, _text(out, err)
    except BaseException:
        _group_kill(p)
        p.wait()
        raise
    finally:
        for signum, prev in saved.items():
            signal.signal(signum, prev)


def detect_kind(argv_base: List[str]) -> str:
    return "pytest" if any(os.path.basename(t) == "pytest" for t in argv_base) else "generic"


def _env_for(kind: str, seed: str, base_env: Optional[Mapping[str, str]],
             randomly: Optional[bool]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    env = dict(base_env if base_env is not None else os.environ)
    replaced = env.pop("PYTEST_ADDOPTS", None)
    env["PYTHONHASHSEED"] = str(seed)
    over: Dict[str, Any] = {"PYTHONHASHSEED": str(seed)}
    if kind == "pytest":
        if randomly is None:
            randomly = importlib.util.find_spec("pytest_randomly") is not None
        opts = "-p no:cacheprovider" + (" -p no:randomly" if randomly else "")
        env["PYTEST_ADDOPTS"] = opts
        over["PYTEST_ADDOPTS"] = opts
    if replaced is not None:
        over["replaced_PYTEST_ADDOPTS"] = replaced
    return env, over


def triage(argv_base: List[str], test_id: str, run: Run, kind: str = "generic", runs: int = 3,
           seed: str = "0", timeout: float = 300.0, base_env: Optional[Mapping[str, str]] = None,
           randomly: Optional[bool] = None) -> Dict[str, Any]:
    if not argv_base:
        raise ValueError("argv_base must not be empty")
    qs.validate_test_id(test_id)
    if runs < 2:
        raise ValueError("runs must be >= 2")
    if timeout <= 0:
        raise ValueError("timeout must be > 0")
    results: List[Dict[str, Any]] = []
    over: Dict[str, Any] = {}
    for _ in range(runs):
        env, over = _env_for(kind, seed, base_env, randomly)
        code, text = run(argv_base + [test_id], env, timeout)
        res = classify(code, text)
        results.append({"outcome": res["outcome"], "exit_code": code, "reasons": res["reasons"]})
    outcomes = [r["outcome"] for r in results]
    if "unmeasured" in outcomes:
        verdict = "unmeasured"
    elif all(o == "fail" for o in outcomes):
        verdict = "stable-failure"
    else:
        verdict = "flake"
    return {"verdict": verdict, "test": test_id, "kind": kind, "env_overrides": over, "runs": results}


VERDICT_RC = {"flake": 0, "stable-failure": 1, "unmeasured": 2}


def _add_run_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--cmd", required=True)
    p.add_argument("--test", required=True)
    p.add_argument("--kind", choices=["pytest", "generic"])
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--seed", default="0")
    p.add_argument("--timeout", type=float, default=300.0)
    p.add_argument("--randomly", choices=["auto", "present", "absent"], default="auto")


def _run_triage(a: argparse.Namespace, run: Run, randomly: Optional[bool]) -> Dict[str, Any]:
    argv = shlex.split(a.cmd)
    if a.randomly != "auto":
        randomly = a.randomly == "present"
    return triage(argv, a.test, run, kind=a.kind or detect_kind(argv), runs=a.runs,
                  seed=a.seed, timeout=a.timeout, randomly=randomly)


def _log_names_test(text: str, test: str) -> bool:
    """True when the log names `test` or its bare name, both word-bounded.

    Evidence only: weak for very short test names (a bare `a` appears in most logs).
    """
    base, bracket, params = test.partition("[")  # params may hold "/" or "::"
    name = base.rsplit("::", 1)[-1].rsplit("/", 1)[-1] + bracket + params
    for cand in (test, name):
        if cand and re.search(r"(?<!\w)" + re.escape(cand) + r"(?!\w)", text):
            return True
    return False


def _failure_evidence(path: Optional[str], test: str) -> Optional[str]:
    """sha256 of a failing log that names `test`, or None when there is none."""
    if not path:
        return None
    try:
        raw = Path(path).read_bytes()
    except OSError as err:
        raise ValueError("cannot read --failure-log: %s" % err)
    text = strip_ansi(raw.decode("utf-8", errors="replace"))
    if classify(1, text)["outcome"] != "fail" or not _log_names_test(text, test):
        return None
    return hashlib.sha256(raw).hexdigest()


def _resolve_day(args: argparse.Namespace, today: Optional[date]) -> date:
    given = getattr(args, "today", None)
    if not given:
        return today or date.today()
    try:
        return date.fromisoformat(given)
    except ValueError:
        raise ValueError("--today must be YYYY-MM-DD, got %r" % given)


def main(argv: Optional[List[str]] = None, *, run: Run = default_run,
         today: Optional[date] = None, randomly: Optional[bool] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd_name", required=True)
    _add_run_args(sub.add_parser("triage"))
    q = sub.add_parser("quarantine").add_subparsers(dest="q_name", required=True)
    add = q.add_parser("add")
    _add_run_args(add)
    add.add_argument("--owner", default="")
    add.add_argument("--ticket", default="")
    add.add_argument("--failure-log", help="log of a real failing run that names --test; "
                     "required when every isolated run passed. Evidence, not proof: the log "
                     "is hand-suppliable and only its sha256 is stored")
    lst = q.add_parser("list")
    lst.add_argument("--today")
    for p in (add, lst):
        p.add_argument("--store")
    args = ap.parse_args(argv)
    try:
        day = _resolve_day(args, today)
        if args.cmd_name == "triage":
            res = _run_triage(args, run, randomly)
            print(json.dumps(res))
            return VERDICT_RC[res["verdict"]]
        path = qs.store_path(args.store)
        if args.q_name == "list":
            return qs.list_entries(path, day)
        qs.validate_entry(args.test, args.owner, args.ticket)
        res = _run_triage(args, run, randomly)
    except ValueError as err:
        print("error: %s" % err, file=sys.stderr)
        return 2
    print(json.dumps(res))
    if res["verdict"] != "flake":
        print("not quarantined: verdict %s" % res["verdict"])
        return 2
    outcomes = [r["outcome"] for r in res["runs"]]
    evidence = None
    if all(o == "pass" for o in outcomes):
        try:
            evidence = _failure_evidence(args.failure_log, args.test)
        except ValueError as err:
            print("error: %s" % err, file=sys.stderr)
            return 2
        if evidence is None:
            print("not quarantined: %d/%d isolated runs passed and no failing log naming %s "
                  "was supplied (--failure-log)" % (len(outcomes), len(outcomes), args.test))
            return 2
    qs.append_row(path, qs.make_row(args.test, args.owner, args.ticket, day, outcomes, evidence))
    return 0


if __name__ == "__main__":
    sys.exit(main())
