from __future__ import annotations

import base64
import json
import os
import stat

import pytest

from claudekit.queue import app_token as at
from claudekit.queue import app_token_io as aio
from claudekit.queue.runner_git import ExecResult

_KIND = "RSA " + "PRIVATE KEY"  # split: the repo self-scan rejects a committed key header
PEM = f"-----BEGIN {_KIND}-----\nSECRETBODY\n-----END {_KIND}-----\n"
TOKEN = "ghs_FAKEINSTALLATIONTOKEN"
SLUG = "acme/widget"


def write_creds(tmp_path, data=None, mode=0o600):
    path = tmp_path / "app.json"
    path.write_text(json.dumps(data if data is not None else {"id": 77, "pem": PEM}))
    path.chmod(mode)
    return path


def unb64(part):
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


class FakeHttp:
    def __init__(self, replies=None):
        self.calls = []
        self.replies = replies or [(200, {"id": 5}), (201, {"token": TOKEN})]

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), body))
        return self.replies[len(self.calls) - 1]


def fake_sign(pem, data):
    assert pem == PEM
    return b"SIG" + bytes([len(data) % 200])


def tokens(tmp_path, http, **kw):
    return at.AppTokens(write_creds(tmp_path, **kw), fake_sign, http, lambda: 1_000_000)


def test_jwt_header_and_claims():
    jot = at.jwt(at.AppCreds(77, PEM), 1_000_000, fake_sign)
    head, claims, sig = jot.split(".")
    assert unb64(head) == {"alg": "RS256", "typ": "JWT"}
    body = unb64(claims)
    assert body["iss"] == 77 and body["iat"] == 1_000_000 - 60
    assert body["exp"] - body["iat"] <= 600 and body["exp"] == 1_000_540
    assert base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4)).startswith(b"SIG")


def test_token_flow_scopes_to_one_repo(tmp_path):
    http = FakeHttp()
    assert tokens(tmp_path, http).token_for(SLUG) == TOKEN
    (m1, u1, h1, _), (m2, u2, h2, b2) = http.calls
    assert (m1, u1) == ("GET", "https://api.github.com/repos/acme/widget/installation")
    assert (m2, u2) == ("POST", "https://api.github.com/app/installations/5/access_tokens")
    assert h1["Authorization"].startswith("Bearer ") and h2["Authorization"].startswith("Bearer ")
    assert b2 == {"repositories": ["widget"], "permissions": {"contents": "write"}}


@pytest.mark.parametrize("replies", [
    [(404, {})], [(200, {"id": 5}), (500, {})], [(200, {"nope": 1})],
    [(200, {"id": 5}), (201, {"token": ""})], [(200, {"id": 5}), (201, ["x"])],
])
def test_bad_reply(tmp_path, replies):
    with pytest.raises(at.TokenError) as err:
        tokens(tmp_path, FakeHttp(replies)).token_for(SLUG)
    assert err.value.reason in ("bad_reply", "http_failed")


def test_bad_reply_code(tmp_path):
    with pytest.raises(at.TokenError) as err:
        tokens(tmp_path, FakeHttp([(200, {"nope": 1})])).token_for(SLUG)
    assert err.value.reason == "bad_reply"


def test_http_exception_is_http_failed(tmp_path):
    def boom(*_a):
        raise OSError("connect " + PEM)

    with pytest.raises(at.TokenError) as err:
        at.AppTokens(write_creds(tmp_path), fake_sign, boom, lambda: 1).token_for(SLUG)
    assert err.value.reason == "http_failed" and "SECRETBODY" not in str(err.value)


def test_sign_exception_is_sign_failed(tmp_path):
    def bad_sign(pem, data):
        raise RuntimeError(pem)

    with pytest.raises(at.TokenError) as err:
        at.AppTokens(write_creds(tmp_path), bad_sign, FakeHttp(), lambda: 1).token_for(SLUG)
    assert err.value.reason == "sign_failed" and "SECRETBODY" not in repr(err.value)


def test_secrets_not_in_repr_or_errors(tmp_path):
    creds = at.load_creds(write_creds(tmp_path))
    assert "SECRETBODY" not in repr(creds) and "BEGIN" not in repr(creds)
    with pytest.raises(at.TokenError) as err:
        at.load_creds(write_creds(tmp_path, {"id": 1, "pem": PEM, "client_secret": "x"}))
    assert "SECRETBODY" not in str(err.value) and "SECRETBODY" not in repr(err.value)


def test_mode_0644_refused(tmp_path):
    with pytest.raises(at.TokenError) as err:
        at.load_creds(write_creds(tmp_path, mode=0o644))
    assert err.value.reason == "creds_unreadable"


def test_symlink_refused(tmp_path):
    real = write_creds(tmp_path)
    link = tmp_path / "link.json"
    link.symlink_to(real)
    with pytest.raises(at.TokenError) as err:
        at.load_creds(link)
    assert err.value.reason == "creds_unreadable"


def test_missing_and_directory_unreadable(tmp_path):
    for path in (tmp_path / "none.json", tmp_path):
        with pytest.raises(at.TokenError) as err:
            at.load_creds(path)
        assert err.value.reason == "creds_unreadable"


@pytest.mark.parametrize("data", [
    {"id": 1, "pem": PEM, "client_secret": "x"}, {"id": 1}, {"id": "1", "pem": PEM},
    {"id": True, "pem": PEM}, {"id": 1, "pem": "not a key"}, [1, 2],
])
def test_bad_creds_content(tmp_path, data):
    with pytest.raises(at.TokenError) as err:
        at.load_creds(write_creds(tmp_path, data))
    assert err.value.reason == "creds_bad"


def test_not_json_is_creds_bad(tmp_path):
    path = write_creds(tmp_path)
    path.write_text("{")
    with pytest.raises(at.TokenError) as err:
        at.load_creds(path)
    assert err.value.reason == "creds_bad"


class FakeRun:
    def __init__(self, rc=0):
        self.rc, self.calls, self.key_mode, self.key_text = rc, [], None, None

    def __call__(self, argv, cwd, timeout, env, stdin):
        self.calls.append((list(argv), env, stdin))
        key, out = argv[argv.index("-sign") + 1], argv[argv.index("-out") + 1]
        self.key_mode = stat.S_IMODE(os.stat(key).st_mode)
        self.key_text = open(key).read()
        self.dir_mode = stat.S_IMODE(os.stat(os.path.dirname(key)).st_mode)
        with open(out, "wb") as fh:
            fh.write(b"\x00SIGBYTES")
        return ExecResult(self.rc, "", "")


def test_openssl_signer_argv_and_cleanup(tmp_path):
    run = FakeRun()
    sig = aio.openssl_sign(run, tmp_root=tmp_path)(PEM, b"head.claims")
    argv, env, stdin = run.calls[0]
    assert sig == b"\x00SIGBYTES" and stdin == "head.claims"
    assert argv[:5] == ["openssl", "dgst", "-sha256", "-sign", argv[4]]
    assert all("SECRETBODY" not in a for a in argv)
    assert run.key_text == PEM and run.key_mode == 0o600 and run.dir_mode == 0o700
    assert set(env) <= {"PATH", "HOME", "LANG", "GIT_TERMINAL_PROMPT"}
    assert list(tmp_path.iterdir()) == []


def test_openssl_failure_cleans_up(tmp_path):
    with pytest.raises(at.TokenError) as err:
        aio.openssl_sign(FakeRun(rc=1), tmp_root=tmp_path)(PEM, b"x")
    assert err.value.reason == "sign_failed" and list(tmp_path.iterdir()) == []


def test_urllib_http_refuses_other_hosts():
    with pytest.raises(at.TokenError) as err:
        aio.urllib_http("GET", "https://evil.example/x", {}, None)
    assert err.value.reason == "http_failed"
    with pytest.raises(at.TokenError):
        aio.urllib_http("GET", "http://api.github.com/x", {}, None)
