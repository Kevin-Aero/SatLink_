import pytest

from modules.calculations.link_budget import (
    calculate_eirp,
    calculate_fspl,
    calculate_received_power,
    dbm_to_dbw,
    dbw_to_dbm,
    watts_to_dbm,
    watts_to_dbw,
)


def test_unit_conversions():
    assert watts_to_dbw(10.0) == 10.0
    assert watts_to_dbm(10.0) == 40.0
    assert dbw_to_dbm(25.0) == 55.0
    assert dbm_to_dbw(55.0) == 25.0
    assert calculate_eirp(10.0, 15.0) == 25.0


def test_invalid_inputs_day1():
    with pytest.raises(ValueError):
        calculate_fspl(-2.2e9, 1000000.0)
    with pytest.raises(ValueError):
        calculate_fspl(2.2e9, 0.0)
    with pytest.raises(ValueError):
        watts_to_dbw(0.0)


def test_link_budget_day1_case():
    results = calculate_received_power(
        tx_power_watts=10.0,
        tx_antenna_gain_dbi=15.0,
        rx_antenna_gain_dbi=35.0,
        frequency_hz=2.2e9,
        slant_range_m=1000000.0,
        additional_losses_db=2.0,
    )
    assert results["eirp_dbw"] == 25.0
    assert results["fspl_db"] == 159.30
    assert results["received_power_dbm"] == -71.30


def test_fspl_increases_by_six_db_on_doubling_frequency_or_distance():
    baseline = calculate_fspl(1e9, 500e3)
    assert calculate_fspl(2e9, 500e3) - baseline == pytest.approx(6.0206, abs=1e-4)
    assert calculate_fspl(1e9, 1e6) - baseline == pytest.approx(6.0206, abs=1e-4)


def test_negative_additional_losses():
    with pytest.raises(ValueError, match="negative"):
        calculate_received_power(100, 15, 30, 2.2e9, 500e3, -2)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_non_finite_inputs_are_rejected(value):
    with pytest.raises(ValueError, match="finite"):
        calculate_fspl(value, 500e3)
    with pytest.raises(ValueError, match="finite"):
        calculate_received_power(100, 15, value, 2.2e9, 500e3)
