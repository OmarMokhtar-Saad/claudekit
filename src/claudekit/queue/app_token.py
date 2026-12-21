"""GitHub App installation tokens: scoped to one repo, contents only, minted per landing.

Pure logic. The signer and the HTTP function are injected (see ``app_token_io``), so nothing here
touches the network or ``openssl``. The PEM and the JWT never appear in an exception or a ``repr``.
"""
from __future__ import annotations

import base64
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

API = "https://api.github.com"
_CODES = ("creds_unreadable", "creds_bad", "sign_failed", "http_failed", "bad_reply")

# pem, signing input -> raw RS256 signature bytes.
Signer = Callable[[str, bytes], bytes]
# method, url, headers, JSON body or None -> (status, parsed JSON).
Http = Callable[[str, str, Mapping[str, str], Optional[Dict[str, Any]]], Tuple[int, Any]]


class TokenError(Exception):
    """Carries only a fixed reason code, never secret text."""

    def __init__(self, reason: str) -> None:
        assert reason in _CODES
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class AppCreds:
    app_id: int
    pem: str = field(repr=False)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _read_private(path: Path) -> str:
    try:
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        raise TokenError("creds_unreadable") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
            raise TokenError("creds_unreadable")
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = -1
            return handle.read()
    except (OSError, UnicodeDecodeError):
        raise TokenError("creds_unreadable") from None
    finally:
        if fd >= 0:
            os.close(fd)


def load_creds(path: Path) -> AppCreds:
    text = _read_private(Path(path))
    try:
        data = json.loads(text)
    except ValueError:
        raise TokenError("creds_bad") from None
    if not isinstance(data, dict) or set(data) != {"id", "pem"}:
        raise TokenError("creds_bad")
    app_id, pem = data["id"], data["pem"]
    if isinstance(app_id, bool) or not isinstance(app_id, int):
        raise TokenError("creds_bad")
    if not isinstance(pem, str) or not pem.startswith("-----BEGIN"):
        raise TokenError("creds_bad")
    return AppCreds(app_id, pem)


def jwt(creds: AppCreds, now: int, sign: Signer) -> str:
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = {"iat": now - 60, "exp": now + 540, "iss": creds.app_id}
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{head}.{body}"
    try:
        signature = sign(creds.pem, signing_input.encode("ascii"))
    except TokenError:
        raise
    except Exception:
        raise TokenError("sign_failed") from None
    return f"{signing_input}.{_b64(signature)}"


class AppTokens:
    def __init__(self, creds_path: Path, sign: Signer, http: Http, clock: Callable[[], float]):
        self._path, self._sign, self._http, self._clock = creds_path, sign, http, clock

    def _call(self, method: str, url: str, bearer: str, body: Optional[Dict[str, Any]]) -> Any:
        headers = {"Authorization": f"Bearer {bearer}", "Accept": "application/vnd.github+json"}
        try:
            status, reply = self._http(method, url, headers, body)
        except TokenError:
            raise
        except Exception:
            raise TokenError("http_failed") from None
        if not isinstance(status, int) or not 200 <= status < 300:
            raise TokenError("http_failed")
        if not isinstance(reply, dict):
            raise TokenError("bad_reply")
        return reply

    def token_for(self, slug: str) -> str:
        """One token for ``owner/name``: contents write on that repo only, valid one hour."""
        creds = load_creds(self._path)
        bearer = jwt(creds, int(self._clock()), self._sign)
        name = slug.split("/", 1)[1]
        found = self._call("GET", f"{API}/repos/{slug}/installation", bearer, None)
        inst = found.get("id")
        if isinstance(inst, bool) or not isinstance(inst, int):
            raise TokenError("bad_reply")
        body = {"repositories": [name], "permissions": {"contents": "write"}}
        made = self._call("POST", f"{API}/app/installations/{inst}/access_tokens", bearer, body)
        token = made.get("token")
        if not isinstance(token, str) or not token:
            raise TokenError("bad_reply")
        return token
