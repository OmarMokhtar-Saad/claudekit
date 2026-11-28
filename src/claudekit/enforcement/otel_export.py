"""OTLP-JSON trace export of the durable event log (stdlib only, no network).

Converts existing ``hook_decision`` and ``delegation_report`` records to
``resourceSpans``. No new event kinds. Other kinds are skipped.
"""
from __future__ import annotations

import calendar
import hashlib
import time
from typing import Any, Dict, Iterable, List

_SPAN_KINDS = ("hook_decision", "delegation_report")


def _hex(text: str, length: int) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def _start_nanos(ts: Any) -> int:
    try:
        return calendar.timegm(time.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ")) * 1_000_000_000
    except ValueError:
        return 0


def _attr(key: str, value: Any) -> Dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if isinstance(value, (dict, list)):
        import json
        return {"key": key, "value": {"stringValue": json.dumps(value, sort_keys=True)}}
    return {"key": key, "value": {"stringValue": str(value)}}


def to_otlp(records: Iterable[Dict[str, Any]], session: str = "") -> Dict[str, Any]:
    """Build an OTLP-JSON document from event records. Deterministic ids."""
    spans: List[Dict[str, Any]] = []
    sess = session
    for index, rec in enumerate(records):
        kind = rec.get("kind")
        if kind not in _SPAN_KINDS:
            continue
        sess = sess or str(rec.get("session_id", ""))
        start = _start_nanos(rec.get("ts"))
        end = start
        attrs = [_attr("ck.kind", kind)]
        if kind == "hook_decision":
            end = start + int(rec.get("duration_ms") or 0) * 1_000_000
            name = "hook:%s" % rec.get("handler", "")
            attrs.append(_attr("ck.hook", rec.get("handler", "")))
            attrs.append(_attr("ck.decision", rec.get("decision", "")))
        else:
            name = "delegation_report"
            attrs.append(_attr("ck.cost_by_tier", rec.get("cost_by_tier", {})))
        if "cache_hit_pct" in rec:
            attrs.append(_attr("ck.cache_hit_pct", rec["cache_hit_pct"]))
        spans.append({
            "traceId": _hex(str(rec.get("session_id", sess)), 32),
            "spanId": _hex("%s|%d" % (rec.get("session_id", sess), index), 16),
            "name": name,
            "kind": 1,
            "startTimeUnixNano": str(start),
            "endTimeUnixNano": str(end),
            "attributes": attrs,
        })
    return {"resourceSpans": [{
        "resource": {"attributes": [_attr("service.name", "claudekit")]},
        "scopeSpans": [{"scope": {"name": "claudekit.enforcement"}, "spans": spans}],
    }]}
