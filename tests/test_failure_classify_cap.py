"""failure-classify reads only the last 200 KiB (gap C-M22: a x10 cap stayed green)."""
from test_failure_classify import SAMPLE_MAP, run_classify, verdict

SAMPLE = SAMPLE_MAP["port-in-use-node"]["text"]
PAD_LINE = "neutral padding line with nothing interesting in it\n"


def _padding(kib):
    return PAD_LINE * (kib * 1024 // len(PAD_LINE) + 1)


def test_marker_beyond_the_200_kib_tail_is_ignored():
    """The marker sits 300 KiB from the end: a cap above 300 KiB would find it."""
    assert verdict(run_classify(SAMPLE + _padding(300)))["class"] == "unknown"


def test_marker_inside_the_tail_is_found():
    """The marker sits 100 KiB from the end: a cap below 100 KiB would lose it."""
    assert verdict(run_classify(SAMPLE + _padding(100)))["category"] == "port_in_use"
