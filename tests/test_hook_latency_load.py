"""Unit tests for the load-aware latency ceiling helper."""

from __future__ import annotations

from hook_latency_load import LOAD_FACTOR_CAP, current_ceiling, load_scaled_ceiling
from hook_latency_probe import verdict


def test_quiet_machine_keeps_the_base_ceiling():
    assert load_scaled_ceiling(4550.0, load=2.0, cores=10) == (4550.0, "")


def test_load_equal_to_cores_keeps_the_base_ceiling():
    assert load_scaled_ceiling(4550.0, load=10.0, cores=10) == (4550.0, "")


def test_high_load_widens_proportionally():
    ceiling, _ = load_scaled_ceiling(1000.0, load=20.0, cores=10)
    assert ceiling == 2000.0


def test_extreme_load_is_capped():
    ceiling, _ = load_scaled_ceiling(1000.0, load=200.0, cores=10)
    assert ceiling == 1000.0 * LOAD_FACTOR_CAP


def test_note_records_the_widening_decision():
    _, note = load_scaled_ceiling(4550.0, load=200.0, cores=10)
    assert "load 200.0 on 10 cores" in note and "x 4.00" in note and "4550.0" in note


def test_zero_cores_is_treated_as_unscaled():
    assert load_scaled_ceiling(100.0, load=50.0, cores=0) == (100.0, "")


def test_current_ceiling_reads_machine_cores(monkeypatch):
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    assert current_ceiling(100.0, load=1.0) == (100.0, "")
    assert current_ceiling(100.0, load=8.0)[0] == 200.0


def test_a_real_regression_still_fails_under_extreme_load():
    ceiling, _ = load_scaled_ceiling(4550.0, load=500.0, cores=10)
    assert verdict(4550.0 * 5, ceiling) is not None
