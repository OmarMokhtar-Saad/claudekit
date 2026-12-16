"""failure-classify reads only the tail of a log, so peak memory stays bounded."""
import importlib.util
import os
import threading
import tracemalloc
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".claude" / "operations" / "scripts" / "failure-classify.py"
SPEC = importlib.util.spec_from_file_location("failure_classify_mem", SCRIPT)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
MiB = 1024 * 1024


def _peak(fn):
    tracemalloc.start()
    try:
        result = fn()
        return result, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


class _Stream:
    def __init__(self, total):
        self.left = total
        self.n = 0

    def read(self, n=-1):
        if self.left <= 0:
            return b""
        size = min(n if n > 0 else self.left, self.left)
        chunk = bytes((self.n + i) % 251 for i in range(size))
        self.n += size
        self.left -= size
        return chunk


def test_file_read_peak_memory_is_bounded(tmp_path):
    """Old: the whole 48 MiB file was read before the tail was sliced."""
    p = tmp_path / "big.log"
    with open(p, "wb") as fh:
        fh.truncate(48 * MiB)
        fh.seek(0, os.SEEK_END)
        fh.write(b"Error: listen EADDRINUSE: address already in use :::3000\n")
    text, peak = _peak(lambda: mod._read(str(p)))
    assert peak < 2 * MiB
    assert "EADDRINUSE" in text


def test_stdin_tail_peak_memory_is_bounded():
    total = 5 * MiB
    ref = _Stream(total)
    expected = b""
    while True:
        chunk = ref.read(65536)
        if not chunk:
            break
        expected = (expected + chunk)[-mod.MAX_BYTES:]
    data, peak = _peak(lambda: mod._tail(_Stream(total)))
    assert peak < 1 * MiB
    assert data == expected and len(data) == mod.MAX_BYTES


@pytest.mark.parametrize("size", [0, 1, 200 * 1024 - 1, 200 * 1024, 200 * 1024 + 1, 3 * 200 * 1024])
def test_tail_equals_naive_slice(tmp_path, size):
    data = bytes(i % 251 for i in range(size))
    p = tmp_path / "x.log"
    p.write_bytes(data)
    assert mod._read(str(p)) == data[-mod.MAX_BYTES:].decode("utf-8", errors="replace")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs mkfifo")
def test_unseekable_file_falls_back(tmp_path):
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    payload = b"a" * (mod.MAX_BYTES + 1000) + b"TAIL-MARK\n"

    def writer():
        with open(fifo, "wb") as fh:
            fh.write(payload)

    t = threading.Thread(target=writer)
    t.start()
    text = mod._read(str(fifo))
    t.join(10)
    assert text == payload[-mod.MAX_BYTES:].decode("utf-8", errors="replace")
    assert text.endswith("TAIL-MARK\n")
