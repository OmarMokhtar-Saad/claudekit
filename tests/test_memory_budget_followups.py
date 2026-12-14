"""P6a follow-ups: unwritable state, Stop nudge repeats, and the 199/200/201 boundary."""
import pytest
from test_memory_budget_hook import ctx, index, start, stop


def test_unwritable_state_dir_still_warns(tmp_path):
    """Mutation: save_state before building output => an OSError swallows the warning."""
    out = start(index(tmp_path, 220), "/dev/null/x")
    assert "NOT loaded" in ctx(out)


def test_stop_nudge_is_not_repeated_until_the_index_grows_again(tmp_path):
    """Mutation: drop _remember in the Stop branch => the second Stop repeats."""
    state = tmp_path / "st"
    mem = index(tmp_path, 170)
    start(mem, state)
    index(tmp_path, 175)
    assert "175 lines" in stop(mem, state).stdout
    assert stop(mem, state).stdout == ""
    index(tmp_path, 176)
    assert "176 lines" in stop(mem, state).stdout


def test_stop_with_unwritable_state_dir_is_silent_and_exit_0(tmp_path):
    """Control: Stop cannot raise when the state dir is unusable."""
    mem = index(tmp_path, 170)
    start(mem, tmp_path / "st")
    index(tmp_path, 175)
    blocker = tmp_path / "file"
    blocker.write_text("x")
    p = stop(mem, blocker / "sub")
    assert p.returncode == 0 and p.stdout == "" and p.stderr == ""


@pytest.mark.parametrize("lines,expect_cut", [(199, False), (200, False), (201, True)])
def test_line_boundary_199_200_201(tmp_path, lines, expect_cut):
    """Boundary only: the cut is the documented 200 lines (UNVERIFIED empirically).

    Mutation: `lines > INDEX_CUT_LINES` -> `>=` turns the 200 row red.
    """
    text = ctx(start(index(tmp_path, lines), tmp_path / "st"))
    # Pin the number itself: moving INDEX_CUT_LINES by one changes this text too.
    assert "(cut at 200 lines" in text and ("%d lines" % lines) in text
    assert ("Past the cut: %d lines are NOT loaded" % (lines - 200) in text) is expect_cut
    assert ("NOT loaded" in text) is expect_cut
    if expect_cut:
        assert "1 lines are NOT loaded" in text and "201 lines" in text
    else:
        assert "Not yet truncated" in text
