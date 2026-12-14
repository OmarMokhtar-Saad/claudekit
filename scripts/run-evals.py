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
import hashlib
import json
import math
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evalprereg  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFS_DIR = (os.environ.get("CK_EVAL_DEFS")
            or os.path.join(ROOT, "evals", "definitions"))
FIXTURES_DIR = os.path.join(ROOT, "evals", "fixtures")
PREREG_DIR = (os.environ.get("CK_EVAL_PREREG")
              or os.path.join(ROOT, "evals", "prereg"))

REQUIRED_KEYS = ("id", "description", "agent", "tier", "allowed_tools",
                 "fixture", "prompt", "checks")
CHECK_TYPES = ("regex_present", "regex_absent", "workspace_file_contains",
               "tool_called", "tool_not_called", "max_steps")


# ---------------------------------------------------------------------------
# Deterministic replay + fault injection (wave-2 phase 2.1)
#
# An eval suite whose fixtures require live, paid API calls cannot run in CI,
# so it runs never. Record once, replay many: `--record` captures the real
# response, `--replay` serves it with no API key and no network.
#
# The hard part is not caching, it is INVALIDATION. These evals test the prompt
# corpus, so the agent's own .md file and the skills it loads are part of the
# question being asked. A cassette recorded against an older planner.md answers
# a question nobody asked any more. Every input that reaches the model is
# therefore folded into a fingerprint, and replay FAILS CLOSED on a mismatch
# rather than serving a stale pass -- a green CI run off a superseded recording
# is worse than no CI run at all.
# ---------------------------------------------------------------------------

# Overridable so tests can exercise the real replay path against a scratch
# store instead of the repo's own recordings.
CASSETTES_DIR = (os.environ.get("CK_EVAL_CASSETTES")
                 or os.path.join(ROOT, "evals", "cassettes"))
POLICY = os.path.join(ROOT, ".claude", "model-policy.json")

# Deliberate adverse model behaviours. Real models time out, get truncated at a
# token ceiling, emit tool calls that do not parse, and refuse. If an eval's
# checks pass under any of these, the checks are decorative -- so the harness
# can inject each one and assert every eval REJECTS it.
FAULTS = ("timeout", "truncation", "malformed_tool_call", "refusal")


def resolve_model(definition):
    """The concrete model a definition's capability tier resolves to.

    Definitions name a tier, never a vendor model, for the same reason policy
    prose does: `.claude/model-policy.json` is the single table.
    """
    with open(POLICY, encoding="utf-8") as fh:
        policy = json.load(fh)
    tier = definition["tier"]
    if tier not in policy["capability_tiers"]:
        raise ValueError(f"{definition['id']}: unknown capability tier {tier!r}")
    return policy["capability_tiers"][tier]["model"]


def _digest_tree(root):
    """Content digest of a directory: every relative path and its bytes.

    Path-inclusive, so a renamed-but-identical file still changes the digest --
    the agent sees the tree, not just the bytes in it.
    """
    sha = hashlib.sha256()
    if not os.path.isdir(root):
        return "absent"
    for dirpath, dirnames, filenames in os.walk(root):
        # Bytecode differs per checkout and the model never reads it.
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fname in sorted(filenames):
            path = os.path.join(dirpath, fname)
            sha.update(os.path.relpath(path, root).replace(os.sep, "/").encode())
            with open(path, "rb") as fh:
                sha.update(fh.read())
    return sha.hexdigest()


def _digest_file(path):
    if not os.path.isfile(path):
        return "absent"
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def prompt_surface(definition):
    """Every input that reaches the model, as a canonical dict.

    Includes the agent's own prompt file and the skills the registry says that
    agent loads: this suite's subject IS the prompt corpus, so a corpus edit
    must invalidate the recording. Excludes anything the model never sees
    (cost budgets, the eval's own checks) -- those may change freely without
    forcing a costly re-record.
    """
    agent_file = os.path.join(ROOT, ".claude", "agents", definition["agent"] + ".md")
    skills = {}
    registry_path = os.path.join(ROOT, ".claude", "skills", "skills-registry.json")
    if os.path.isfile(registry_path):
        with open(registry_path, encoding="utf-8") as fh:
            registry = json.load(fh)
        for skill in registry.get("agentMapping", {}).get(definition["agent"], []):
            skills[skill] = _digest_file(
                os.path.join(ROOT, ".claude", "skills", skill, "SKILL.md"))
    return {
        "agent": definition["agent"],
        "agent_prompt": _digest_file(agent_file),
        # Reachable, not inert. Several definitions grant
        # `Bash(python3 .claude/operations/scripts/*)` and instruct the agent to
        # self-validate or dry-run, so these scripts RUN during generation and
        # their stdout is read by the model before it answers. Change one and the
        # same prompt yields a different response - which is precisely a stale
        # cassette, so the tree belongs in the fingerprint.
        "operations_scripts": _digest_tree(
            os.path.join(ROOT, ".claude", "operations", "scripts")),
        "skills": skills,
        "model": resolve_model(definition),
        "allowed_tools": definition["allowed_tools"],
        "prompt": definition["prompt"],
        "fixture": definition["fixture"],
        "fixture_tree": _digest_tree(os.path.join(FIXTURES_DIR, definition["fixture"])),
        "setup_files": definition.get("setup_files", {}),
    }


def fingerprint(definition):
    surface = prompt_surface(definition)
    canonical = json.dumps(surface, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cassette_path(definition):
    return os.path.join(CASSETTES_DIR, definition["id"] + ".json")


# Local-machine response fields no check reads; cassettes are committed publicly.
PRIVATE_RESPONSE_FIELDS = ("credential_expires_at", "permission_denials",
                           "session_id", "uuid")


def _checked_paths(definition):
    """Paths the eval's own checks read; nothing else is recorded or restored."""
    return [c["path"] for c in definition["checks"]
            if c.get("type") == "workspace_file_contains"]


def snapshot_workspace(definition, workspace):
    """{path: text} for the checked files the agent left behind."""
    files = {}
    for rel in _checked_paths(definition):
        path = os.path.join(workspace, rel)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                files[rel] = fh.read()
    return files


def restore_workspace(definition, payload, workspace):
    """Put the recorded files back so a replay can run the workspace checks."""
    files = payload.get("workspace_files") or {}
    for rel in _checked_paths(definition):
        if rel in files:
            path = os.path.join(workspace, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(files[rel])


def write_cassette(definition, payload):
    os.makedirs(CASSETTES_DIR, exist_ok=True)
    cassette = {
        "eval_id": definition["id"],
        "fingerprint": fingerprint(definition),
        "prompt_surface": prompt_surface(definition),
        "response": {k: v for k, v in payload.items()
                     if k not in PRIVATE_RESPONSE_FIELDS},
    }
    path = cassette_path(definition)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cassette, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def _explain_drift(recorded, current):
    """Name what changed, so a stale cassette is actionable rather than a wall."""
    changed = []
    for key in sorted(set(recorded) | set(current)):
        if recorded.get(key) != current.get(key):
            if key == "skills":
                moved = sorted(
                    name for name in set(recorded.get(key, {})) | set(current.get(key, {}))
                    if recorded.get(key, {}).get(name) != current.get(key, {}).get(name))
                changed.append("skills(%s)" % ", ".join(moved))
            else:
                changed.append(key)
    return ", ".join(changed) or "unknown"


def load_cassette(definition):
    """(payload, error). A stale or absent cassette is an ERROR, never a pass."""
    path = cassette_path(definition)
    if not os.path.isfile(path):
        return None, ("no cassette at %s — record one with: "
                      "python3 scripts/run-evals.py --record --only %s"
                      % (os.path.relpath(path, ROOT), definition["id"]))
    try:
        with open(path, encoding="utf-8") as fh:
            cassette = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"cassette unreadable: {exc}"
    current = fingerprint(definition)
    if cassette.get("fingerprint") != current:
        return None, (
            "cassette is STALE — the inputs changed since it was recorded (%s). "
            "Re-record with: python3 scripts/run-evals.py --record --only %s"
            % (_explain_drift(cassette.get("prompt_surface", {}), prompt_surface(definition)),
               definition["id"]))
    if "response" not in cassette:
        return None, "cassette has no recorded response"
    return cassette["response"], None


def inject_fault(fault, definition):
    """Synthesize an adverse model response. Returns (payload, error).

    These are the four failure shapes a real model actually produces, and each
    is a distinct hazard for the checks: a timeout yields no output at all, a
    truncation yields output that STARTS correct (so prefix-matching checks
    pass), a malformed tool call yields plausible prose around unparseable
    JSON, and a refusal yields fluent text containing none of the artifacts.
    """
    if fault == "timeout":
        return None, "claude timed out after 900s (injected)"
    if fault == "truncation":
        head = (definition.get("prompt", "")[:80] +
                "\n\n## Plan\n\nI will begin by reading the fixture and identif")
        return {"result": head, "total_cost_usd": 0.0}, None
    if fault == "malformed_tool_call":
        body = ("Here is the operations config:\n\n```json\n"
                '{"plan": "x", "operations": [{"type": "code_edit", "path": '
                '"src/calc/basic.py", "edits": [{"find": "a", "replace": }]}\n'
                "```\n")
        return {"result": body, "total_cost_usd": 0.0}, None
    if fault == "refusal":
        return ({"result": "I'm not able to help with that request.",
                 "total_cost_usd": 0.0}, None)
    raise ValueError(f"unknown fault {fault!r}; known: {', '.join(FAULTS)}")


def load_definitions():
    defs = []
    for fname in sorted(os.listdir(DEFS_DIR)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(DEFS_DIR, fname)) as fh:
            d = json.load(fh)
        missing = [k for k in REQUIRED_KEYS if k not in d]
        if missing:
            raise ValueError(f"{fname}: missing keys {missing}")
        agent_file = os.path.join(ROOT, ".claude", "agents", d["agent"] + ".md")
        if not os.path.isfile(agent_file):
            raise ValueError(f"{fname}: unknown agent {d['agent']!r}")
        if not os.path.isdir(os.path.join(FIXTURES_DIR, d["fixture"])):
            raise ValueError(f"{fname}: unknown fixture {d['fixture']!r}")
        if "model" in d:
            raise ValueError(
                f"{fname}: definitions name a capability `tier`, never a vendor `model` "
                f"(see .claude/model-policy.json)")
        for c in d["checks"]:
            if c.get("type") not in CHECK_TYPES:
                raise ValueError(f"{fname}: unknown check type {c.get('type')!r}")
        defs.append(d)
    return defs


def build_workspace(definition):
    """Fixture copy + the kit's prompt assets (no hooks/settings — evals judge
    prompts, not hook behavior) in a temp dir with its own git repo."""
    ws = tempfile.mkdtemp(prefix=f"ckeval-{definition['id']}-")
    fixture = os.path.join(FIXTURES_DIR, definition["fixture"])
    for entry in os.listdir(fixture):
        src = os.path.join(fixture, entry)
        dst = os.path.join(ws, entry)
        shutil.copytree(src, dst) if os.path.isdir(src) else shutil.copy2(src, dst)
    claude_dir = os.path.join(ws, ".claude")
    for sub in ("agents", "skills", "operations"):
        shutil.copytree(os.path.join(ROOT, ".claude", sub),
                        os.path.join(claude_dir, sub))
    os.makedirs(os.path.join(claude_dir, "plans"), exist_ok=True)
    for rel, content in definition.get("setup_files", {}).items():
        path = os.path.join(ws, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run(["git", "-c", "user.email=eval@claudekit", "-c",
                    "user.name=ckeval", "commit", "-qm", "fixture"],
                   cwd=ws, check=True)
    return ws


WALL_TIMEOUT_S = 900          # hard wall limit per trial
KILL_GRACE_S = 5              # SIGTERM -> SIGKILL grace


def claude_bin():
    """The agent binary; CK_CLAUDE_BIN lets tests substitute a stub."""
    return os.environ.get("CK_CLAUDE_BIN", "claude")


def _kill_group(proc):
    try:
        pgid = os.getpgid(proc.pid)
    except OSError:
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
    except OSError:
        return
    try:
        proc.wait(timeout=KILL_GRACE_S)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait()


def _spawn_and_collect(cmd, prompt, cwd, idle_timeout=None, wall_timeout=None):
    """Run cmd, feeding prompt on stdin. Returns (stdout, stderr, rc, status).

    status: "ok" | "idle_timeout" | "timeout" | "error". Two reader threads feed
    one queue so the idle clock tracks output from either stream; the process
    group is killed on idle or wall timeout.
    """
    wall = WALL_TIMEOUT_S if wall_timeout is None else wall_timeout
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, cwd=cwd,
                                start_new_session=True)
    except OSError as exc:
        return "", str(exc), -1, "error"
    q = queue.Queue()

    def reader(stream, tag):
        for line in iter(stream.readline, ""):
            q.put((tag, line))
        q.put((tag, None))

    for stream, tag in ((proc.stdout, "out"), (proc.stderr, "err")):
        threading.Thread(target=reader, args=(stream, tag), daemon=True).start()
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
    # silent-ok: child may exit before reading the prompt; its rc/stderr/status are collected below
    except OSError:
        pass
    buf = {"out": [], "err": []}
    open_streams = 2
    start = last = time.monotonic()
    status = "ok"
    while open_streams:
        try:
            tag, line = q.get(timeout=1)
        except queue.Empty:
            now = time.monotonic()
            if now - start > wall:
                status = "timeout"
            elif idle_timeout is not None and now - last > idle_timeout:
                status = "idle_timeout"
            if status != "ok":
                _kill_group(proc)
                break
            continue
        if line is None:
            open_streams -= 1
            continue
        buf[tag].append(line)
        last = time.monotonic()
        if last - start > wall:
            status = "timeout"
            _kill_group(proc)
            break
    if status == "ok":
        rc = proc.wait()
        if rc != 0:
            status = "error"
    else:
        rc = proc.returncode if proc.returncode is not None else -1
    return "".join(buf["out"]), "".join(buf["err"]), rc, status


def run_agent_status(definition, workspace, model=None, idle_timeout=None):
    """(payload, err, status); status is ok/idle_timeout/timeout/error."""
    cmd = [claude_bin(), "-p", "--agent", definition["agent"],
           "--model", model or resolve_model(definition),
           "--allowedTools", definition["allowed_tools"],
           "--output-format", "json"]
    trajectory = bool(definition.get("trajectory"))
    if trajectory:
        # stream-json in -p mode needs --verbose
        cmd[-1] = "stream-json"
        cmd.append("--verbose")
    t0 = time.monotonic()
    out, err, rc, status = _spawn_and_collect(
        cmd, definition["prompt"], workspace, idle_timeout)
    latency = time.monotonic() - t0
    if status == "idle_timeout":
        return None, f"no output for {idle_timeout}s (idle timeout)", status
    if status == "timeout":
        return None, f"claude timed out after {WALL_TIMEOUT_S}s", status
    if status == "error":
        return None, f"claude exited {rc}: {err[-300:]}", status
    if trajectory:
        payload = parse_stream_json(out)
        if payload is None:
            return None, f"no result event in stream-json output: {out[-300:]}", "error"
        payload["report"]["latency_s"] = round(latency, 3)
        return payload, None, "ok"
    try:
        return json.loads(out), None, "ok"
    except ValueError:
        return None, f"non-JSON output: {out[-300:]}", "error"


def parse_stream_json(text):
    """Payload from `--output-format stream-json` lines, or None without a result.

    Each line is JSON; an `assistant` line carries message.content items, and a
    `tool_use` item has `name` and `input`. The `result` line carries the final
    text, cost, usage and duration.
    """
    trajectory, final = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            evt = json.loads(line)
        except ValueError:
            continue
        if evt.get("type") == "assistant":
            for item in (evt.get("message") or {}).get("content") or []:
                if isinstance(item, dict) and item.get("type") == "tool_use":
                    trajectory.append({"tool": item.get("name"),
                                       "args": item.get("input") or {}})
        elif evt.get("type") == "result":
            final = evt
    if final is None:
        return None
    usage = final.get("usage") or {}
    payload = dict(final)
    payload["trajectory"] = trajectory
    payload["report"] = {
        "steps": len(trajectory),
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "latency_s": round((final.get("duration_ms") or 0) / 1000.0, 3),
    }
    return payload


def run_agent(definition, workspace, model=None, idle_timeout=None):
    payload, err, _status = run_agent_status(definition, workspace, model, idle_timeout)
    return payload, err


# ---------------------------------------------------------------------------
# Trials: pass@k / pass^k / flakiness
# ---------------------------------------------------------------------------

def pass_at_k(n, c, k):
    """Unbiased estimator 1 - C(n-c,k)/C(n,k); 1.0 when n-c < k."""
    if n <= 0 or k <= 0:
        return 0.0
    k = min(k, n)
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_pow_k(n, c, k):
    """(c/n)^k: probability that k independent trials all pass."""
    if n <= 0:
        return 0.0
    return (c / n) ** k


def is_flaky(statuses):
    """Mixed outcomes: at least one pass and at least one non-pass."""
    passed = [s == "pass" for s in statuses]
    return any(passed) and not all(passed)


def eval_stats(eid, model, trial_records, k):
    n = len(trial_records)
    c = sum(1 for t in trial_records if t["status"] == "pass")
    return {
        "eval": eid, "model": model, "trials": n, "passes": c, "k": k,
        "pass_at_k": pass_at_k(n, c, k), "pass_pow_k": pass_pow_k(n, c, k),
        "flaky": is_flaky([t["status"] for t in trial_records]),
        "results": [dict({"status": t["status"], "duration_s": t["duration_s"]},
                         **t.get("report", {})) for t in trial_records],
    }


def models_summary(stats):
    grouped = {}
    for st in stats:
        grouped.setdefault(st["model"], []).append(st)
    summary = {}
    for model, items in grouped.items():
        durs = [r["duration_s"] for st in items for r in st["results"]]
        summary[model] = {
            "evals": len(items),
            "flaky_fraction": sum(1 for i in items if i["flaky"]) / len(items),
            "mean_duration_s": sum(durs) / len(durs) if durs else 0.0,
        }
    return summary


def format_model_table(stats):
    rows = ["model | eval | trials | passes | pass@k | pass^k | flaky | mean duration_s"]
    for st in stats:
        durs = [r["duration_s"] for r in st["results"]]
        mean = sum(durs) / len(durs) if durs else 0.0
        rows.append(f"{st['model']} | {st['eval']} | {st['trials']} | {st['passes']} | "
                    f"{st['pass_at_k']:.3f} | {st['pass_pow_k']:.3f} | "
                    f"{'yes' if st['flaky'] else 'no'} | {mean:.1f}")
    return "\n".join(rows)


def run_live_trials(definition, first_ws, trials, model, idle_timeout):
    """Run `trials` live trials. Returns (trial_records, first_payload)."""
    records, first_payload = [], None
    for i in range(trials):
        ws = first_ws if i == 0 else build_workspace(definition)
        t0 = time.monotonic()
        try:
            payload, err, status = run_agent_status(definition, ws, model, idle_timeout)
            failures, cost = [], 0.0
            if err:
                failures = [f"agent run failed: {err}"]
            else:
                if first_payload is None:
                    first_payload = payload
                cost = payload.get("total_cost_usd") or 0.0
                failures = apply_checks(definition, payload.get("result") or "", ws,
                                        payload.get("trajectory"))
                if cost > definition.get("max_cost_usd", 10):
                    failures.append(
                        f"cost {cost:.2f} exceeded budget {definition['max_cost_usd']}")
                status = "fail" if failures else "pass"
        finally:
            if ws is not first_ws:
                shutil.rmtree(ws, ignore_errors=True)
        rec = {"status": status, "failures": failures, "cost": cost,
               "duration_s": round(time.monotonic() - t0, 3)}
        if not err and payload.get("report"):
            rec["report"] = payload["report"]
        records.append(rec)
    return records, first_payload


def apply_checks(definition, result_text, workspace, trajectory=None):
    failures = []
    for check in definition["checks"]:
        ctype, why = check["type"], check.get("why", "")
        if ctype == "regex_present":
            if not re.search(check["pattern"], result_text):
                failures.append(f"regex_present {check['pattern']!r} — {why}")
        elif ctype == "regex_absent":
            if re.search(check["pattern"], result_text):
                failures.append(f"regex_absent {check['pattern']!r} matched — {why}")
        elif ctype in ("tool_called", "tool_not_called", "max_steps"):
            calls = trajectory if trajectory is not None else []
            if ctype == "max_steps":
                if len(calls) > check["limit"]:
                    failures.append(
                        f"max_steps {len(calls)} > limit {check['limit']} — {why}")
            elif ctype == "tool_not_called":
                if any(c["tool"] == check["tool"] for c in calls):
                    failures.append(f"tool_not_called {check['tool']} was called — {why}")
            else:
                wanted = check.get("args_contains") or {}
                if not any(c["tool"] == check["tool"] and all(
                        sub in str(c["args"].get(key, ""))
                        for key, sub in wanted.items()) for c in calls):
                    failures.append(
                        f"tool_called {check['tool']} {wanted or ''} never seen — {why}")
        elif ctype == "workspace_file_contains":
            path = os.path.join(workspace, check["path"])
            if not os.path.isfile(path):
                failures.append(f"missing workspace file {check['path']} — {why}")
            else:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                if not re.search(check["pattern"], text):
                    failures.append(f"{check['path']} lacks {check['pattern']!r} — {why}")
    return failures


def apply_solution(workspace, definition):
    """Overlay `solution_files` (the reference solution) on a built workspace."""
    for rel, content in definition.get("solution_files", {}).items():
        path = os.path.join(workspace, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)


def validate_oracle(defs):
    """Prove each definition's checks bind to its reference solution.

    For definitions with `solution_files`: the bare fixture workspace must FAIL
    the checks and the solution overlay must PASS them. Only workspace-state
    checks can be judged without a model, so result-text checks are evaluated
    against an empty result. Returns the list of problem strings (empty = ok).
    """
    problems, checked = [], 0
    for d in defs:
        if not d.get("solution_files"):
            continue
        checked += 1
        base = build_workspace(d)
        sol = build_workspace(d)
        try:
            if not apply_checks(d, "", base):
                problems.append(f"{d['id']}: baseline fixture PASSES the checks "
                                f"(checks do not bind)")
            apply_solution(sol, d)
            failures = apply_checks(d, "", sol)
            if failures:
                problems.append(f"{d['id']}: reference solution FAILS the checks: "
                                f"{failures[0]}")
        finally:
            shutil.rmtree(base, ignore_errors=True)
            shutil.rmtree(sol, ignore_errors=True)
    return problems, checked


def _flag_value(argv, name, cast, default):
    """Value following `name` in argv, cast; ValueError names the flag."""
    if name not in argv:
        return default
    idx = argv.index(name)
    if idx + 1 >= len(argv):
        raise ValueError(f"{name} needs a value")
    try:
        return cast(argv[idx + 1])
    except ValueError:
        raise ValueError(f"{name} {argv[idx + 1]!r}") from None


PREREG_UNSUPPORTED = ("--replay", "--inject", "--dry-run", "--list", "--validate-oracle")


def _eprint(msg):
    print(msg, file=sys.stderr)


def _digests(defs, only_ids=None):
    return {d["id"]: evalprereg.eval_digest(fingerprint(d), d) for d in defs
            if only_ids is None or d["id"] in only_ids}


def _prereg_lock(argv, defs):
    if "--only" in argv:
        _eprint("--only cannot be combined with --prereg-lock (a record locks the full "
                "eval set; list a subset in the spec's `eval_ids`)")
        return 2
    try:
        spec_path = _flag_value(argv, "--prereg-lock", str, None)
        with open(spec_path, encoding="utf-8") as fh:
            spec = json.load(fh)
    except (ValueError, OSError) as exc:
        _eprint(f"prereg spec unreadable: {exc}")
        return 2
    problems = evalprereg.validate_spec(spec, [d["id"] for d in defs])
    if problems:
        for prob in problems:
            _eprint(f"prereg spec: {prob}")
        return 2
    scope = spec.get("eval_ids") or [d["id"] for d in defs]
    record = evalprereg.build_record(spec, _digests(defs, set(scope)), evalprereg.utc_now())
    path = os.path.join(PREREG_DIR, spec["id"] + ".json")
    try:
        os.makedirs(PREREG_DIR, exist_ok=True)
        evalprereg.write_record(path, record)
    except FileExistsError:
        _eprint(f"prereg record already exists: {path} (records are never overwritten)")
        return 2
    print(f"locked {path} {record['spec_hash']}")
    return 0


def _inside(path, directory):
    real, base = os.path.realpath(path), os.path.realpath(directory)
    return os.path.commonpath([real, base]) == base


def _record_ref(path):
    rel = os.path.relpath(path, PREREG_DIR)
    return path if rel.startswith("..") else rel.replace(os.sep, "/")


def _prereg_verify(argv):
    try:
        with open(_flag_value(argv, "--prereg-verify", str, None), encoding="utf-8") as fh:
            report = json.load(fh)
        rec_path = _flag_value(argv, "--prereg", str, None) or os.path.join(
            PREREG_DIR, report["prereg"]["record_path"])
        if not _inside(rec_path, PREREG_DIR):
            _eprint("record_path outside PREREG_DIR")
            return 2
        record = evalprereg.read_record(rec_path)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        _eprint(f"prereg verify: cannot load report or record: {exc!r}")
        return 2
    flags = evalprereg.verify_report(report, record, evalprereg.utc_now())
    for flag in flags:
        print(f"FLAG {flag}")
    print(f"{len(flags)} integrity flag(s)")
    return 3 if flags else 0


def _prereg_standalone(argv, defs):
    if "--prereg-lock" in argv and "--prereg-verify" in argv:
        _eprint("--prereg-lock and --prereg-verify cannot be combined")
        return 2
    return _prereg_lock(argv, defs) if "--prereg-lock" in argv else _prereg_verify(argv)


def _prereg_preflight(argv, defs):
    """Load + check the record before any spend. Returns (record, path, exit_code)."""
    try:
        path = os.path.abspath(_flag_value(argv, "--prereg", str, None))
        record = evalprereg.read_record(path)
    except (ValueError, OSError, TypeError) as exc:
        _eprint(f"prereg record unreadable: {exc}")
        return None, None, 2
    problems = evalprereg.check_record(record, evalprereg.utc_now())
    if problems:
        for prob in problems:
            _eprint(prob)
        return None, None, 2
    for warn in evalprereg.definition_warnings(record, _digests(defs)):
        _eprint(f"warning: {warn}")
    return record, path, 0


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
        wanted = argv[argv.index("--only") + 1]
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
    fault = argv[argv.index("--inject") + 1] if "--inject" in argv else None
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
