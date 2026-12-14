"""Atomic write and strict read for files adapt writes into other repos."""
from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Optional

from .core import AdaptError


def write_atomic(path: Path, text: str) -> None:
    """Write via a same-directory temp file: fsync file, os.replace, fsync directory.

    Non-negotiable: this writes into other people's repositories, so an interrupted
    or concurrent run must not be able to leave a half-written file. The temp file is
    removed if the replace fails, so no `.tmp` residue survives a failure either.
    """
    link = path
    path = Path(os.path.realpath(str(path)))
    if not path.parent.is_dir():  # a dangling symlink into a missing directory
        raise OSError(f"cannot write {link}: it resolves to {path}, whose directory does not exist")
    tmp = path.parent / f"{path.name}.{uuid.uuid4().hex}.tmp"
    # Replacing an existing file must not change its mode, so carry the existing mode
    # across; a file that does not exist yet keeps the umask-derived mode. The temp file
    # asks for the target's own mode (umask applied) so it is never wider than the
    # target while the content is written.
    try:
        existing: Optional[int] = os.stat(str(path)).st_mode
    except OSError:
        existing = None
    request = 0o644 if existing is None else existing & 0o777  # new file: never wider than 0644
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), request)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if existing is not None:
            os.chmod(str(tmp), existing & 0o7777)
        os.replace(str(tmp), str(path))
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        dir_fd = os.open(str(path.parent), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def read_text_strict(path: Path) -> str:
    """Read with an explicit encoding, and fail closed on prose we cannot decode.

    Locale-dependent decoding is what made a hook crash on one invalid byte earlier
    in this repo's history; an undecodable target here is a refusal, never a partial
    write.

    BYTES, then decode. `Path.read_text` opens in text mode, so universal-newline
    translation turned every `\r\n` into `\n` before the writer ever saw it -- which
    defeated the keepends splice in `apply_region` entirely and rewrote the endings of
    lines outside the region, the exact contract violation that splice exists to
    prevent. A CRLF-only file merely looked correct because it was normalised
    consistently; a MIXED file exposed it.
    """
    try:
        return Path(path).read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AdaptError(f"{path}: not valid UTF-8 ({exc}); refusing to write") from exc
