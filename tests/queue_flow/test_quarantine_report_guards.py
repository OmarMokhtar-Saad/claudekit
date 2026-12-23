"""Each accounting guard alone, on hand-written segments, with its mutant."""
from __future__ import annotations

import pytest

from queue_flow.helpers.quarantine_logs import (
    FAILED_LINE,
    accounted,
    mutant,
    no_banner_check,
    segment,
    write_log,
)

# name -> (segment, guard substring to delete from runner_report.py)
MUTANTS = {
    "error_line": (segment("ERROR tests/t.py::x", FAILED_LINE),
                   ' or line.startswith("ERROR ")'),
    "error_count": (segment(summary="1 failed, 1 error in 0.10s"),
                    " or _ERROR_COUNT.search(summaries[-1])"),
    "failed_count": (segment(summary="2 failed in 0.10s"),
                     " and int(counted.group(1)) == failed"),
}


def test_the_plain_segment_is_accounted(tmp_path):
    assert accounted(write_log(tmp_path, segment())) is True


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_guard_alone_blocks(tmp_path, name):
    text, guard = MUTANTS[name]
    suite = write_log(tmp_path, text)
    assert accounted(suite) is False
    assert accounted(suite, mutant(guard, "")) is True


@pytest.mark.parametrize("banner", [
    "!!!!!!! _pytest.outcomes.Exit: enough !!!!!!!", "!!!!!!! custom stop !!!!!!!"])
@pytest.mark.parametrize("place", ["before", "after"])
def test_banner_anywhere_blocks(tmp_path, banner, place):
    text = segment(before=banner) if place == "before" else segment() + banner + "\n"
    suite = write_log(tmp_path, text)
    assert accounted(suite) is False
    assert accounted(suite, no_banner_check()) is True


def test_banner_in_a_green_pass_blocks(tmp_path):
    suite = write_log(tmp_path, segment(), "!!! custom stop !!!\n1 passed in 0.10s\n",
                      codes=(1, 0))
    assert accounted(suite) is False


@pytest.mark.parametrize("text", [
    segment(before="[gw0] node down: Not properly terminated"),
    "F\n" + FAILED_LINE + "\n1 failed in 0.10s\n",
    segment(summary=""),
    segment("FAILED tests/t.py::test_a b - assert 0"),
    segment("stopping after 1 failures", FAILED_LINE),
], ids=["xdist_stop", "no_header", "no_summary", "id_with_space", "stopping_after"])
def test_unaccounted_segments(tmp_path, text):
    assert accounted(write_log(tmp_path, text)) is False


@pytest.mark.parametrize("codes,want", [
    ((1, 0), True), ((1, 5), True), ((1, 2), False), ((1, -1), False)])
def test_every_pass_code_must_be_ordinary(tmp_path, codes, want):
    suite = write_log(tmp_path, segment(), "1 passed in 0.10s\n", codes=codes)
    assert accounted(suite) is want


@pytest.mark.parametrize("codes", [(), (0,), (1, 0)])
def test_nothing_red_or_too_few_offsets(tmp_path, codes):
    assert accounted(write_log(tmp_path, segment(), codes=codes)) is False


def test_missing_log_is_not_accounted(tmp_path):
    suite = write_log(tmp_path, segment())
    suite.log.unlink()
    assert accounted(suite) is False
