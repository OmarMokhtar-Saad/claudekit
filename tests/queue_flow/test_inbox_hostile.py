import json
import os

import pytest

from claudekit.queue.handlers import HANDLERS
from claudekit.queue.inbox import KEEP_REJECTED, MAX_BYTES, Inbox
from queue_flow.helpers.fakes import FixedClock, enqueue_payload, seq_uuid, tmp_store


def _inbox(tmp_path) -> Inbox:
    inbox = Inbox(tmp_path / "inbox", FixedClock(), seq_uuid())
    inbox.dir.mkdir(parents=True, exist_ok=True)
    return inbox


def _put(inbox: Inbox, name: str, content) -> None:
    data = content if isinstance(content, bytes) else json.dumps(content).encode()
    (inbox.dir / name).write_bytes(data)


def _rejected(inbox: Inbox):
    return sorted(p.name for p in (inbox.dir / "rejected").iterdir())


@pytest.mark.parametrize("content, why", [
    (b"{nope", "bad JSON"),
    ([1, 2], "not an object"),
    ({"kind": "boom", "payload": {"repo": "demo"}}, "unknown kind"),
    ({"kind": "grant", "payload": {"repo": "demo"}}, "no handler"),
    ({"kind": "enqueue", "payload": {"repo": "demo", "pr": -1}}, "handler"),
])
def test_bad_files_rejected_with_why_state_untouched(tmp_path, content, why):
    inbox, store = _inbox(tmp_path), tmp_store(tmp_path)
    _put(inbox, "001.json", content)
    assert inbox.ingest(store, HANDLERS) == {"ingested": 0, "rejected": 1}
    assert _rejected(inbox) == ["001.json", "001.json.why"]
    assert why in (inbox.dir / "rejected" / "001.json.why").read_text()
    assert store.repos() == []


def test_oversize_file_rejected_unread(tmp_path):
    inbox = _inbox(tmp_path)
    _put(inbox, "big.json", b"x" * (MAX_BYTES + 1))
    assert inbox.ingest(tmp_store(tmp_path), HANDLERS)["rejected"] == 1
    assert "larger" in (inbox.dir / "rejected" / "big.json.why").read_text()


def test_symlink_and_directory_rejected_without_following(tmp_path):
    inbox = _inbox(tmp_path)
    secret = tmp_path / "secret.json"
    secret.write_text(json.dumps({"kind": "enqueue", "payload": enqueue_payload(1)}))
    os.symlink(secret, inbox.dir / "link.json")
    (inbox.dir / "dir.json").mkdir()
    result = inbox.ingest(tmp_store(tmp_path), HANDLERS)
    assert result == {"ingested": 0, "rejected": 2}
    assert secret.exists()
    assert not tmp_store(tmp_path).root.exists()


def test_drop_refuses_oversize_and_bad_kind(tmp_path):
    inbox = _inbox(tmp_path)
    with pytest.raises(ValueError):
        inbox.drop("enqueue", {"title": "x" * MAX_BYTES})
    with pytest.raises(ValueError):
        inbox.drop("nuke", {})


def test_rejected_keeps_200_newest(tmp_path):
    inbox, store = _inbox(tmp_path), tmp_store(tmp_path)
    for i in range(KEEP_REJECTED + 5):
        _put(inbox, f"{i:04d}.json", b"{bad")
    inbox.ingest(store, HANDLERS)
    names = [n for n in _rejected(inbox) if not n.endswith(".why")]
    assert len(names) == KEEP_REJECTED
    assert names[0] == "0005.json" and not (inbox.dir / "rejected" / "0000.json.why").exists()


def test_corrupt_state_skips_that_repo_and_drains_the_rest(tmp_path):
    inbox, store = _inbox(tmp_path), tmp_store(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    corrupt = store.path("broken")
    corrupt.write_bytes(b"{not json")
    _put(inbox, "001.json", {"kind": "enqueue", "payload": {**enqueue_payload(1), "repo": "broken"}})
    _put(inbox, "002.json", {"kind": "enqueue", "payload": enqueue_payload(2)})
    assert inbox.ingest(store, HANDLERS) == {"ingested": 1, "rejected": 0}
    assert (inbox.dir / "001.json").exists()
    assert corrupt.read_bytes() == b"{not json"
    assert [e.pr for e in store.load("demo").entries] == [2]
