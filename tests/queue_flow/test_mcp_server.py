import io
import json

import pytest

from claudekit.queue.mcp_server import DRAIN_CHUNK, MAX_LINE, SUPPORTED, serve
from claudekit.queue.mcp_tools import Context
from queue_flow.helpers.fakes import make_entry
from queue_flow.helpers.mcp_driver import (
    init_line,
    replies,
    rpc,
    seed,
    serve_bytes,
    store_for,
    tool_line,
)

PING = rpc("ping", 9)


def _run(tmp_path, *chunks):
    rc, lines = serve_bytes(tmp_path, b"".join(chunks))
    assert rc == 0
    return replies(lines)


def test_initialize_negotiates_versions(tmp_path):
    for version in SUPPORTED:
        (r,) = _run(tmp_path, init_line(version))
        assert r["result"]["protocolVersion"] == version
    (r,) = _run(tmp_path, init_line("1999-01-01"))
    res = r["result"]
    assert res["protocolVersion"] == "2025-06-18" and res["capabilities"] == {"tools": {}}
    assert res["serverInfo"]["name"] == "ck-queue"


def test_notifications_silent_and_ping_before_init(tmp_path):
    out = _run(tmp_path, rpc("notifications/initialized", None), rpc("notifications/x", None),
               PING)
    assert out == [{"jsonrpc": "2.0", "id": 9, "result": {}}]


def test_list_before_initialize_and_double_initialize(tmp_path):
    out = _run(tmp_path, rpc("tools/list", 1), init_line(id=2), init_line(id=3),
               rpc("tools/list", 4))
    assert out[0]["error"]["code"] == -32002
    assert out[2]["error"]["code"] == -32600 and out[2]["id"] == 3
    assert len(out[3]["result"]["tools"]) == 4


def test_call_works_before_initialized_notification(tmp_path):
    seed(tmp_path, "demo", make_entry(pr=1))
    call = tool_line("queue_status", {})
    out = _run(tmp_path, init_line(), call, rpc("notifications/initialized", None), call)
    assert [o["result"]["isError"] for o in out[1:]] == [False, False]


@pytest.mark.parametrize("data,code", [
    (b"{nope\n", -32700), (b"[]\n", -32600), (b'{"jsonrpc":"2.0","id":1}\n', -32600),
    (b'{"jsonrpc":"2.0","id":true,"method":"ping"}\n', -32600),
    (b'{"jsonrpc":"2.0","id":1.5,"method":"ping"}\n', -32600),
])
def test_bad_messages(tmp_path, data, code):
    (r,) = _run(tmp_path, data)
    assert r["error"]["code"] == code and r["id"] is None


def test_unknown_method_tool_and_arguments(tmp_path):
    out = _run(tmp_path, init_line(), rpc("nope", 2), tool_line("nope", {}, 3),
               rpc("tools/call", 4, {"name": "queue_status", "arguments": []}))
    assert [o["error"]["code"] for o in out[1:]] == [-32601, -32602, -32602]


class _Recorder(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.sizes = []

    def readline(self, size=-1):
        self.sizes.append(size)
        return super().readline(size)


def test_line_cap_and_drain(tmp_path):
    ok = b'{"jsonrpc":"2.0","id":1,"method":"ping"}' + b" " * (MAX_LINE - 40) + b"\n"
    assert len(ok) == MAX_LINE + 1
    big = b"x" * (1 << 20) + b"\n"
    pad = b'{"jsonrpc":"2.0","id":5,"method":"ping","p":"' + b"a" * (1 << 20) + b'"}\n'
    out = _run(tmp_path, ok, big, PING, pad, PING)
    assert out[0]["result"] == {}
    assert [o.get("error", {}).get("code") for o in out[1:]] == [-32600, None, -32600, None]
    assert out[1]["id"] is None and out[1]["error"]["message"] == "message too large"


def test_oversize_without_newline_and_bad_utf8(tmp_path):
    out = _run(tmp_path, b"x" * (1 << 20))
    assert len(out) == 1 and out[0]["error"]["code"] == -32600
    out = _run(tmp_path, b"\xff\xfe{}\n", PING)
    assert [o.get("error", {}).get("code") for o in out] == [-32700, None]


def test_readline_sizes_are_bounded(tmp_path):
    inp = _Recorder(b"x" * (1 << 20) + b"\n" + PING)
    out = io.BytesIO()
    serve(inp, out, Context(store_for(tmp_path), False))
    assert inp.sizes[0] == MAX_LINE + 1
    assert all(s in (MAX_LINE + 1, DRAIN_CHUNK) for s in inp.sizes)


def test_output_is_ascii_json_lines_and_broken_pipe(tmp_path):
    seed(tmp_path, "demo", make_entry(title="caf\u00e9"))
    rc, lines = serve_bytes(tmp_path, init_line() + tool_line("queue_status", {}))
    assert rc == 0 and len(lines) == 2
    for line in lines:
        line.decode("ascii")
        json.loads(line)

    class Broken(io.BytesIO):
        def write(self, _):
            raise BrokenPipeError

    assert serve(io.BytesIO(PING), Broken(), Context(store_for(tmp_path), False)) == 0
