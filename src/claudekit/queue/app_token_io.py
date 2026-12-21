"""Effects behind ``app_token``: signing with ``openssl`` and one HTTPS call to the GitHub API."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from claudekit.queue.app_token import Signer, TokenError
from claudekit.queue.dispatch_ports import RunEnv, scrub_env

_PREFIX = "https://api.github.com/"
_TIMEOUT_S = 30


def openssl_sign(run: RunEnv, tmp_root: Optional[Path] = None) -> Signer:
    """RS256 signer: the PEM goes to a 0600 file in a fresh 0700 dir, never into argv."""

    def sign(pem: str, data: bytes) -> bytes:
        root = str(tmp_root) if tmp_root is not None else tempfile.gettempdir()
        workdir = Path(tempfile.mkdtemp(prefix="ck-app-", dir=root))
        try:
            os.chmod(workdir, 0o700)
            key, out = workdir / "key.pem", workdir / "sig.bin"
            fd = os.open(str(key), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(pem)
            argv = ["openssl", "dgst", "-sha256", "-sign", str(key), "-out", str(out)]
            done = run(argv, None, _TIMEOUT_S, scrub_env(), data.decode("ascii"))
            if done.returncode != 0:
                raise TokenError("sign_failed")
            blob = out.read_bytes()
            if not blob:
                raise TokenError("sign_failed")
            return blob
        except OSError:
            raise TokenError("sign_failed") from None
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    return sign


def urllib_http(method: str, url: str, headers: Mapping[str, str],
                body: Optional[Dict[str, Any]]) -> Tuple[int, Any]:
    """One HTTPS request to api.github.com; any other URL is refused."""
    if not url.startswith(_PREFIX):
        raise TokenError("http_failed")
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT_S) as resp:  # noqa: S310  # nosec B310 (https prefix checked)
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (OSError, ValueError):
        raise TokenError("http_failed") from None
