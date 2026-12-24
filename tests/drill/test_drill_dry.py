"""Merge-queue drill: this PR must never land (plan-queue-fake-pr-drill)."""


def test_drill_dry_never_land() -> None:
    raise AssertionError("drill: never land")
