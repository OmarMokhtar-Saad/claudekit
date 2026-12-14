"""Eval agent execution: spawn `claude -p`, collect and parse the stream.

Split out of run-evals.py; behaviour unchanged.
"""
import json
import os
import queue
import signal
import subprocess
import threading
import time

from evalcassette import resolve_model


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
