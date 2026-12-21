"""urllib_http: the real request path, with urlopen faked (no network)."""
from __future__ import annotations

import io
import json
import urllib.error

import pytest

from claudekit.queue import app_token_io as aio
from claudekit.queue.app_token import TokenError

URL = "https://api.github.com/app/installations/1/access_tokens"


class _Resp(io.BytesIO):
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_posts_json_and_parses_reply(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(method=req.get_method(), body=req.data, ctype=req.get_header("Content-type"),
                    auth=req.get_header("Authorization"), timeout=timeout)
        return _Resp(json.dumps({"token": "t"}).encode())

    monkeypatch.setattr(aio.urllib.request, "urlopen", fake_urlopen)
    body = {"repositories": ["r"]}
    status, reply = aio.urllib_http("POST", URL, {"Authorization": "Bearer j"}, body)
    assert (status, reply) == (201, {"token": "t"})
    assert seen["method"] == "POST" and seen["ctype"] == "application/json"
    assert json.loads(seen["body"]) == body
    assert seen["auth"] == "Bearer j" and seen["timeout"] == 30


def test_http_error_returns_code(monkeypatch):
    def fake_urlopen(req, timeout):
        raise urllib.error.HTTPError(URL, 401, "no", {}, None)

    monkeypatch.setattr(aio.urllib.request, "urlopen", fake_urlopen)
    assert aio.urllib_http("GET", URL, {}, None) == (401, {})


@pytest.mark.parametrize("exc", [OSError("down"), ValueError("bad json")])
def test_network_or_parse_failure_is_http_failed(monkeypatch, exc):
    def fake_urlopen(req, timeout):
        raise exc

    monkeypatch.setattr(aio.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(TokenError, match="http_failed"):
        aio.urllib_http("GET", URL, {}, None)
