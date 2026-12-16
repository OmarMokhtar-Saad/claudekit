#!/usr/bin/env python3
"""ClaudeKit eval harness (task 010) — behavioral evals for the prompt corpus.

Structural tests assert the prompt TEXT; evals assert the BEHAVIOR: each eval
spawns a real agent (`claude -p --agent <name>`) in an isolated fixture
workspace and applies checks to its output and to the workspace state.
Derived from the 2026-07-08 end-to-end pipeline run.

Evals cost real API money (~$0.2–1.5 each) — they are NOT part of pytest.
Run them deliberately:

    python3 scripts/run-evals.py --list
    python3 scripts/run-evals.py --dry-run          # validate definitions, no API calls
    python3 scripts/run-evals.py                    # run all (LIVE, costs money)
    python3 scripts/run-evals.py --only <eval-id>   # run one

Record once, replay many — the replay path needs no API key and no network:

    python3 scripts/run-evals.py --record           # LIVE, then save cassettes
    python3 scripts/run-evals.py --replay           # cassettes only, free, CI-safe

A cassette is bound to a fingerprint of everything the model saw, including the
agent's own prompt file and the skills it loads. Edit the corpus and replay
FAILS CLOSED rather than serving a stale pass.

Prove the checks actually bind, with no API calls:

    python3 scripts/run-evals.py --inject refusal   # exits 0 only if EVERY eval fails

Pre-register a hypothesis before a comparison run (see evals/prereg/README.md):

    python3 scripts/run-evals.py --prereg-lock spec.json    # write the hashed record
    python3 scripts/run-evals.py --prereg REC --trials 4 --json > report.json
    python3 scripts/run-evals.py --prereg-verify report.json  # flag post-run edits

Exit codes: 0 all pass · 1 failures · 2 bad invocation/definitions ·
3 pre-registration integrity flag (all evals passed; only with --prereg*).
"""
import json
import os
import shutil
import sys

# Sibling modules load fresh on every import of this script: the path/env
# constants (CK_EVAL_DEFS, CK_EVAL_PREREG, CK_EVAL_CASSETTES) are read at import,
# and tests load this file repeatedly under different environments.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for _m in ("evaldefs", "evalcassette", "evalrun", "evalgrade", "evalprereg_cli"):
    sys.modules.pop(_m, None)
import evalcassette  # noqa: E402,F401  (tests patch evalcassette.CASSETTES_DIR)
import evaldefs  # noqa: E402,F401  (tests patch evaldefs.DEFS_DIR)
import evalprereg  # noqa: E402,F401
from evalcassette import (  # noqa: E402,F401
    CASSETTES_DIR,
    FAULTS,
    POLICY,
    PRIVATE_RESPONSE_FIELDS,
    _checked_paths,
    _digest_file,
    _digest_tree,
    _explain_drift,
    cassette_path,
    fingerprint,
    inject_fault,
    load_cassette,
    prompt_surface,
    resolve_model,
    restore_workspace,
    snapshot_workspace,
    write_cassette,
)
from evaldefs import (  # noqa: E402,F401
    CHECK_TYPES,
    DEFS_DIR,
    FIXTURES_DIR,
    PREREG_DIR,
    REQUIRED_KEYS,
    ROOT,
    build_workspace,
    load_definitions,
)
from evalgrade import (  # noqa: E402,F401
    apply_checks,
    apply_solution,
    eval_stats,
    format_model_table,
    is_flaky,
    models_summary,
    pass_at_k,
    pass_pow_k,
    run_live_trials,
    validate_oracle,
)
from evalprereg_cli import (  # noqa: E402,F401
    PREREG_UNSUPPORTED,
    _digests,
    _eprint,
    _flag_value,
    _inside,
    _prereg_lock,
    _prereg_preflight,
    _prereg_standalone,
    _prereg_verify,
    _record_ref,
)
from evalrun import (  # noqa: E402,F401
    KILL_GRACE_S,
    WALL_TIMEOUT_S,
    _kill_group,
    _spawn_and_collect,
    claude_bin,
    parse_stream_json,
    run_agent,
    run_agent_status,
)


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    if "--prereg" in argv and any(f in argv for f in PREREG_UNSUPPORTED):
        _eprint("--prereg needs a live run; it cannot be combined with "
                + ", ".join(PREREG_UNSUPPORTED))
        return 2
    try:
        defs = load_definitions()
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"DEFINITION ERROR: {exc}", file=sys.stderr)
        return 2
    if "--list" in argv:
        for d in defs:
            print(f"{d['id']:32} {d['agent']}/{d['tier']:13} — {d['description']}")
        return 0
    if "--prereg-lock" in argv or "--prereg-verify" in argv:
        return _prereg_standalone(argv, defs)
    if "--only" in argv:
        try:
            wanted = _flag_value(argv, "--only", str, None)
        except ValueError as exc:
            print(f"bad flag value: {exc}", file=sys.stderr)
            return 2
        defs = [d for d in defs if d["id"] == wanted]
        if not defs:
            print(f"no eval named {wanted!r}", file=sys.stderr)
            return 2
    if not defs:
        print("no eval definitions matched — refusing to report a vacuous pass",
              file=sys.stderr)
        return 2
    try:
        trials = _flag_value(argv, "--trials", int, 1)
        k_arg = _flag_value(argv, "--k", int, None)
        model_override = _flag_value(argv, "--model", str, None)
        idle_timeout = _flag_value(argv, "--idle-timeout", float, None)
    except ValueError as exc:
        print(f"bad flag value: {exc}", file=sys.stderr)
        return 2
    if trials < 1 or (k_arg is not None and k_arg < 1) or (
            idle_timeout is not None and idle_timeout <= 0):
        print("--trials/--k must be >= 1 and --idle-timeout > 0", file=sys.stderr)
        return 2
    k = k_arg if k_arg is not None else trials
    if k > trials:
        print(f"--k ({k}) cannot exceed --trials ({trials})", file=sys.stderr)
        return 2
    prereg_rec, prereg_path = None, None
    if "--prereg" in argv:
        prereg_rec, prereg_path, code = _prereg_preflight(argv, defs)
        if code:
            return code
    started_at = evalprereg.utc_now()
    json_mode = "--json" in argv
    out = sys.stderr if json_mode else sys.stdout
    if "--validate-oracle" in argv:
        problems, checked = validate_oracle(defs)
        for prob in problems:
            print(f"ORACLE FAIL {prob}", file=sys.stderr)
        if problems:
            return 1
        print(f"oracle OK: {checked} definition(s) with solution_files validated; "
              f"{len(defs) - checked} without solution_files skipped.")
        return 0
    if "--dry-run" in argv:
        for d in defs:
            ws = build_workspace(d)
            ok = os.path.isdir(os.path.join(ws, ".claude", "agents"))
            shutil.rmtree(ws, ignore_errors=True)
            print(f"OK {d['id']} (definition + workspace build)" if ok
                  else f"FAIL {d['id']}: workspace build")
        print(f"\n{len(defs)} definition(s) valid. No agents were run.")
        return 0

    replay = "--replay" in argv
    record = "--record" in argv
    try:
        fault = _flag_value(argv, "--inject", str, None)
    except ValueError as exc:
        print(f"bad flag value: {exc}", file=sys.stderr)
        return 2
    if replay and any(flag in argv for flag in ("--trials", "--k", "--json")):
        print("--replay serves recorded responses and takes no --trials/--k/--json",
              file=sys.stderr)
        return 2
    if replay and record:
        print("--replay and --record are mutually exclusive", file=sys.stderr)
        return 2
    if fault and fault not in FAULTS:
        print(f"unknown fault {fault!r}; known: {', '.join(FAULTS)}", file=sys.stderr)
        return 2
    if fault and (replay or record):
        print("--inject runs no model; drop --replay/--record", file=sys.stderr)
        return 2

    results, total_cost, stats = [], 0.0, []
    for d in defs:
        ws = build_workspace(d)
        label = fault and f"inject:{fault}" or (replay and "replay") or (
            record and "record") or d["tier"]
        print(f"→ {d['id']} ({d['agent']}/{label}) ...", flush=True, file=out)
        try:
            records = None
            if fault:
                payload, err = inject_fault(fault, d)
            elif replay:
                payload, err = load_cassette(d)
                if not err:
                    restore_workspace(d, payload, ws)
            else:
                records, payload = run_live_trials(
                    d, ws, trials, model_override, idle_timeout)
                err = None
                stats.append(eval_stats(
                    d["id"], model_override or resolve_model(d), records, k))
                total_cost += sum(r["cost"] for r in records)
                bad = next((r for r in records if r["status"] != "pass"), None)
                if payload is None or (record and bad):
                    results.append((d["id"], bad["failures"] if bad else [], 0.0))
                    continue
            if err:
                results.append((d["id"], [f"agent run failed: {err}"], 0.0))
                continue
            if record:
                files = snapshot_workspace(d, ws)
                if files:
                    payload = dict(payload, workspace_files=files)
                path = write_cassette(d, payload)
                print(f"   recorded {os.path.relpath(path, ROOT)}", file=out)
            if records is not None:
                bad = next((r for r in records if r["status"] != "pass"), None)
                results.append((d["id"], bad["failures"] if bad else [],
                                sum(r["cost"] for r in records)))
                continue
            cost = payload.get("total_cost_usd") or 0.0
            total_cost += cost
            failures = apply_checks(d, payload.get("result") or "", ws,
                                    payload.get("trajectory"))
            if cost > d.get("max_cost_usd", 10):
                failures.append(f"cost {cost:.2f} exceeded budget {d['max_cost_usd']}")
            results.append((d["id"], failures, cost))
        finally:
            shutil.rmtree(ws, ignore_errors=True)

    if fault:
        # Inverted on purpose: injecting a broken model response and still
        # PASSING means the checks do not bind. Green here == every eval
        # correctly rejected the fault.
        print(f"\n===== FAULT INJECTION: {fault} =====")
        survived = [eid for eid, failures, _c in results if not failures]
        for eid, failures, _c in results:
            verdict = "REJECTED (good)" if failures else "PASSED DESPITE FAULT (bad)"
            print(f"[{verdict}] {eid}")
            for f in failures[:2]:
                print(f"    · {f}")
        if survived:
            print(f"\n{len(survived)} eval(s) passed a deliberately broken response: "
                  f"{', '.join(survived)}")
            print("Their checks do not bind. Tighten them before trusting this suite.")
            return 1
        print(f"\nAll {len(results)} eval(s) rejected the injected {fault}.")
        return 0

    print("\n===== EVAL REPORT =====", file=out)
    failed = 0
    for eid, failures, cost in results:
        status = "PASS" if not failures else "FAIL"
        failed += bool(failures)
        print(f"[{status}] {eid}  (${cost:.2f})", file=out)
        for f in failures:
            print(f"    ✗ {f}", file=out)
    print(f"\n{len(results) - failed}/{len(results)} passed · total cost ${total_cost:.2f}",
          file=out)
    if stats and (trials > 1 or model_override or json_mode):
        print("\n" + format_model_table(stats), file=out)
    payload_out = {"evals": stats, "models": models_summary(stats)}
    block = None
    if prereg_rec is not None:
        block = evalprereg.evaluate_run(prereg_rec, {
            "digests_now": _digests(defs), "stats": stats, "total_cost": total_cost,
            "trials": trials, "started_at": started_at})
        print("\n" + evalprereg.format_block(block), file=out)
        payload_out["prereg"] = dict(block, record_path=_record_ref(prereg_path))
    if json_mode:
        print(json.dumps(payload_out, indent=2))
    return 1 if failed else (3 if block and block["flags"] else 0)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
