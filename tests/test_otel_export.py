"""OTLP-JSON trace export."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parent.parent / "src")
sys.path.insert(0, SRC)

from claudekit.enforcement import eventlog  # noqa: E402
from claudekit.enforcement.otel_export import to_otlp  # noqa: E402


def _hook(**kw):
    f = {"event": "PreToolUse", "handler": "h", "tier": "blocking", "exit_code": 0,
         "decision": "ALLOW", "merged_decision": "ALLOW", "tool_name": "Bash",
         "duration_ms": 12, "stderr_preview": "", "ts": "2026-01-01T00:00:00Z"}
    f.update(kw)
    return eventlog.new_event("hook_decision", "sess-1", **f)


def _deleg(**kw):
    f = {"direct_calls": 1, "agent_calls": 2, "test_runs": 0, "peak_context": 10,
         "main_tokens": 5, "subagent_tokens": 6, "cost_by_tier": {"haiku": 1.5},
         "ts": "2026-01-01T00:00:01Z"}
    f.update(kw)
    return eventlog.new_event("delegation_report", "sess-1", **f)


def _spans(doc):
    return doc["resourceSpans"][0]["scopeSpans"][0]["spans"]


def _keys(span):
    return {a["key"] for a in span["attributes"]}


def test_ids_deterministic_and_hex_lengths():
    recs = [_hook(), _deleg()]
    a, b = _spans(to_otlp(recs)), _spans(to_otlp(recs))
    assert a == b
    for s in a:
        assert re.fullmatch(r"[0-9a-f]{32}", s["traceId"])
        assert re.fullmatch(r"[0-9a-f]{16}", s["spanId"])
    assert a[0]["spanId"] != a[1]["spanId"]


def test_hook_decision_duration_to_end_time():
    s = _spans(to_otlp([_hook(duration_ms=12)]))[0]
    assert int(s["endTimeUnixNano"]) - int(s["startTimeUnixNano"]) == 12_000_000
    assert s["name"] == "hook:h"


def test_delegation_report_becomes_span_with_attributes():
    s = _spans(to_otlp([_deleg()]))[0]
    assert s["name"] == "delegation_report"
    assert s["startTimeUnixNano"] == s["endTimeUnixNano"]
    assert {"ck.kind", "ck.cost_by_tier"} <= _keys(s)


def test_cache_hit_pct_present_and_absent():
    with_pct = _deleg()
    with_pct["cache_hit_pct"] = 80.5
    assert "ck.cache_hit_pct" in _keys(_spans(to_otlp([with_pct]))[0])
    assert "ck.cache_hit_pct" not in _keys(_spans(to_otlp([_deleg()]))[0])


def test_unknown_kind_skipped():
    rec = {"kind": "mystery", "ts": "2026-01-01T00:00:00Z", "session_id": "s"}
    assert len(_spans(to_otlp([rec, _hook()]))) == 1
    assert len(_spans(to_otlp([rec]))) == 0


def test_cli_trace_export_writes_valid_json(tmp_path):
    events = tmp_path / ".claude" / "runtime" / "events"
    events.mkdir(parents=True)
    eventlog.append(str(events / "s1.jsonl"), _hook())
    out = tmp_path / "t.json"
    env = dict(os.environ, PYTHONPATH=SRC)
    proc = subprocess.run(
        [sys.executable, "-m", "claudekit.cli.main", "trace", "export", "s1",
         "--out", str(out)], cwd=str(tmp_path), env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert len(_spans(json.loads(out.read_text()))) == 1
