"""Atomic file writes and a flock-based read-modify-write helper (stdlib only).

Ops scripts run as plain `python3 script.py` with no install, so this sibling module
carries the logic instead of importing `claudekit.adapt` (which keeps its own copy of the
fsync ordering; tests pin both to the same contract).

Durability claim: replace ordering is crash-consistent (file fsync, os.replace, directory
fsync). On macOS/APFS a directory fsync does not force a media flush (F_FULLFSYNC would),
so this is not a power-loss guarantee. Windows has no `fcntl`: the lock degrades to a no-op.
"""
import contextlib
import hashlib
import os
import tempfile
import time
import uuid
from typing import Callable, Iterator, Optional

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]


def _fsync_dir(directory: str) -> None:
    """fsync a directory; filesystems that refuse it are tolerated."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write_text(path: str, text: str, encoding: str = "utf-8", secret: bool = False) -> None:
    """Write `text` via same-dir temp file, fsync, os.replace, directory fsync.

    A symlink is written through to its target (created when the link dangles); a link
    whose target directory is missing raises OSError with a clear message. A new file is
    capped at 0644 (0600 when `secret`); an existing file keeps its own mode.
    """
    link = path
    path = os.path.realpath(path)
    parent = os.path.dirname(path)
    if not os.path.isdir(parent):
        raise OSError(f"cannot write {link}: it resolves to {path}, whose directory does not exist")
    name = os.path.basename(path)
    tmp = os.path.join(parent, f"{name}.{uuid.uuid4().hex}.tmp")
    try:
        existing: Optional[int] = os.stat(path).st_mode
    except OSError:
        existing = None
    # The kernel applies the umask to the request. Asking for the target's own mode keeps
    # the temp file no wider than the target while the content is written; a new file
    # asks for 0o644 (0o600 when secret), so a umask of 0 cannot make it world-writable.
    request = (0o600 if secret else 0o644) if existing is None else existing & 0o777
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), request)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if existing is not None:
            os.chmod(tmp, existing & 0o7777)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _fsync_dir(parent)


def _lock_path(target: str) -> str:
    digest = hashlib.sha256(os.path.realpath(target).encode("utf-8")).hexdigest()[:16]
    # No uid in the name: older code used ck-lock-<digest>, and old and new versions must
    # exclude each other while a fleet is mid-upgrade.
    return os.path.join(tempfile.gettempdir(), "ck-lock-" + digest)


@contextlib.contextmanager
def file_lock(target: str, timeout: float = 5.0) -> Iterator[None]:
    """Hold an exclusive flock for `target`.

    TimeoutError when busy; OSError when the lock file is unusable.
    """
    if fcntl is None:  # pragma: no cover - Windows
        yield
        return
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(_lock_path(target), flags, 0o600)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    raise TimeoutError("lock busy") from e
                time.sleep(0.05)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def locked_update(path: str, fn: Callable[[Optional[str]], Optional[str]],
                  timeout: float = 5.0) -> bool:
    """Read `path` (None if absent), apply `fn`, write atomically if changed, under a lock."""
    with file_lock(path, timeout):
        try:
            with open(path, encoding="utf-8", newline="") as fh:
                text: Optional[str] = fh.read()
        except FileNotFoundError:
            text = None
        new = fn(text)
        if new is not None and new != text:
            atomic_write_text(path, new)
            return True
    return False
