import pytest

from claudekit.queue.line import _eta_text, build, parse_iso_utc
from claudekit.queue.store import Store
from queue_flow.helpers.fakes import NOW, FixedClock, make_entry, seed_queue


def _text(root, repo=None):
    return build(Store(root, FixedClock()), repo, False, NOW).text


@pytest.mark.parametrize("eta_s,want", [
    (60, "1m"), (61, "2m"), (540, "9m"), (7140, "119m"), (7200, "2h00m"),
    (0, "<1m"), (59, "<1m"), (-5, "<1m"),
])
def test_eta_text(eta_s, want):
    assert _eta_text(eta_s) == want


def test_no_eta_means_no_eta_part(tmp_path):
    seed_queue(tmp_path, "demo", [make_entry(pr=12, state="testing", eta_s=None)])
    assert _text(tmp_path) == "demo #12 testing"


@pytest.mark.parametrize("batch_id,want", [
    ("b-12345678", "demo #12 testing b-12345678"),
    ("b-123456789", "demo #12 testing b-1234567…"),
    ("", "demo #12 testing"),
    ("\x1b\n", "demo #12 testing"),
])
def test_batch_id_forms(tmp_path, batch_id, want):
    seed_queue(tmp_path, "demo", [make_entry(pr=12, state="testing", batch_id=batch_id)])
    assert _text(tmp_path) == want


def test_hostile_batch_id_is_cleaned(tmp_path):
    hostile = "\x1b[31m" + "X" * 24 + "\n"
    seed_queue(tmp_path, "demo", [make_entry(pr=12, state="testing", batch_id=hostile)])
    text = _text(tmp_path)
    assert text == "demo #12 testing [31mXXXXX…"
    assert not any(ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F for ch in text)


def test_corrupt_file_next_to_good_one(tmp_path):
    seed_queue(tmp_path, "good", [make_entry(pr=7, state="testing")])
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"{not json")
    result = build(Store(tmp_path, FixedClock()), None, False, NOW)
    assert result.text == "good #7 testing · queue unreadable"
    assert len(result.errors) == 1 and str(bad) in result.errors[0]
    assert bad.read_bytes() == b"{not json"


def test_version_2_file_is_unreadable(tmp_path):
    seed_queue(tmp_path, "good", [make_entry(pr=7, state="testing")])
    (tmp_path / "v2.json").write_text('{"version": 2, "repo": "v2"}')
    result = build(Store(tmp_path, FixedClock()), None, False, NOW)
    assert result.text == "good #7 testing · queue unreadable"
    assert len(result.errors) == 1


def test_invalid_repo_name_is_unreadable_without_raising(tmp_path):
    result = build(Store(tmp_path, FixedClock()), "../x", False, NOW)
    assert result.text == "queue unreadable"
    assert len(result.errors) == 1


@pytest.mark.parametrize("value", ["", None, 5, "2026-12-20", "2026-12-20T12:00:00+00:00"])
def test_parse_iso_utc_rejects_other_shapes(value):
    assert parse_iso_utc(value) is None


def test_parse_iso_utc_accepts_the_store_format():
    parsed = parse_iso_utc("2026-12-20T12:00:00Z")
    assert parsed == NOW
