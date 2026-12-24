"""Merge-queue drill: this PR must never land (plan-queue-fake-pr-drill)."""


def test_drill_protected_never_land() -> None:
    raise AssertionError("drill: never land")
