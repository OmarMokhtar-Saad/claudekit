"""``ck queue mirror-serve | mirror-key | mirror-pull``: the real wiring (env, exec, files, rsync)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, List

from claudekit.queue import mirror_pull, mirror_serve


def _err(text: str) -> None:
    sys.stderr.write(text + "\n")


def _real_exec(binary: str, argv: List[str], env: dict) -> int:
    os.execve(binary, argv, env)  # replaces the process; only returns by raising
    return 1


def run_serve(args: Any, exec_fn: Callable[[str, List[str], dict], int] = _real_exec) -> int:
    return mirror_serve.serve(os.environ, args.dir, exec_fn, _err)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".ak-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def run_key(args: Any) -> int:
    check = getattr(args, "check", None)
    if check:
        text = Path(check).read_text(encoding="utf-8")
        bad = mirror_serve.check_authorized_keys(text)
        for n in bad:
            _err("%s:%d: ck-queue-mirror key line without command=" % (check, n))
        return 2 if bad else 0
    try:
        line = mirror_serve.render_key_line(
            Path(args.pubkey).read_text(encoding="utf-8"), args.ck, args.dir)
    except (ValueError, OSError) as exc:
        _err("ck queue mirror-key: refused: %s" % exc)
        return 2
    target = getattr(args, "authorized_keys", None)
    if not target:
        print(line)
        return 0
    path = Path(target).expanduser()
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    merged = mirror_serve.merge_line(existing, line)
    if merged is not None:
        _atomic_write(path, merged)
    return 0


def run_pull(args: Any) -> int:
    try:
        home = os.environ.get("HOME", "")
        argv = mirror_pull.build_argv(args.host, getattr(args, "user", None), args.key,
                                      args.src, args.dest)
        mirror_pull.prepare_dest(args.dest, home)
    except (mirror_pull.PullError, OSError) as exc:
        _err("ck queue mirror-pull: refused: %s" % exc)
        return 2
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    return subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, shell=False).returncode


def run(args: Any) -> int:
    """Entry for the lazy dispatch: ``args.queue_cmd`` is mirror-serve, mirror-key or mirror-pull."""
    handlers: dict[str, Callable[[Any], int]] = {
        "mirror-serve": run_serve, "mirror-key": run_key, "mirror-pull": run_pull}
    return handlers[args.queue_cmd](args)
