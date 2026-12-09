import pytest

from modules.calculations.link_budget import (
    calculate_c_n0,
    calculate_distance_sensitivity,
    calculate_eb_n0,
    calculate_eirp,
    calculate_fspl,
    calculate_link_margin,
    calculate_received_power,
    calculate_thermal_noise,
    dbm_to_dbw,
    dbw_to_dbm,
    evaluate_link_budget,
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


def test_thermal_noise_calculation():
    noise = calculate_thermal_noise(system_temp_k=290.0, bandwidth_hz=1e6)
    assert pytest.approx(noise["noise_power_watts"], rel=1e-3) == 4.00388e-15
    assert noise["noise_power_dbm"] == -113.98


def test_invalid_inputs_day2():
    with pytest.raises(ValueError):
        calculate_thermal_noise(system_temp_k=-10.0, bandwidth_hz=1e6)
    with pytest.raises(ValueError):
        calculate_thermal_noise(system_temp_k=290.0, bandwidth_hz=0.0)
    with pytest.raises(ValueError):
        calculate_c_n0(received_power_dbw=-100.0, system_temp_k=-5.0)
    with pytest.raises(ValueError):
        calculate_eb_n0(c_n0_db_hz=80.0, bit_rate_bps=0.0)


def test_link_quality_metrics():
    c_n0 = calculate_c_n0(received_power_dbw=-101.31, system_temp_k=290.0)
    assert c_n0 == pytest.approx(102.67, abs=0.01)

    eb_n0 = calculate_eb_n0(c_n0_db_hz=c_n0, bit_rate_bps=1e6)
    assert eb_n0 == pytest.approx(42.67, abs=0.01)

    margin = calculate_link_margin(available_eb_n0_db=eb_n0, required_eb_n0_db=10.0)
    assert margin == pytest.approx(32.67, abs=0.01)


def test_link_performance_assessment_thresholds():
    res_pass = evaluate_link_budget(
        tx_power_watts=10.0,
        tx_antenna_gain_dbi=15.0,
        rx_antenna_gain_dbi=35.0,
        frequency_hz=2.2e9,
        slant_range_m=1000000.0,
        system_temp_k=290.0,
        bandwidth_hz=1e6,
        bit_rate_bps=1e6,
        required_eb_n0_db=10.0,
        additional_losses_db=2.0,
    )
    assert res_pass["is_link_closed"] is True
    assert "PASS" in res_pass["link_status"]
    assert res_pass["link_margin_db"] > 0

    res_fail = evaluate_link_budget(
        tx_power_watts=10.0,
        tx_antenna_gain_dbi=15.0,
        rx_antenna_gain_dbi=35.0,
        frequency_hz=2.2e9,
        slant_range_m=1000000.0,
        system_temp_k=290.0,
        bandwidth_hz=1e6,
        bit_rate_bps=1e6,
        required_eb_n0_db=50.0,
        additional_losses_db=2.0,
    )
    assert res_fail["is_link_closed"] is False
    assert "FAIL" in res_fail["link_status"]
    assert res_fail["link_margin_db"] < 0


def test_distance_sensitivity_monotonicity():
    sensitivity = calculate_distance_sensitivity(
        tx_power_watts=10.0,
        tx_antenna_gain_dbi=15.0,
        rx_antenna_gain_dbi=35.0,
        frequency_hz=2.2e9,
        system_temp_k=290.0,
        bandwidth_hz=1e6,
        bit_rate_bps=1e6,
        required_eb_n0_db=10.0,
        min_slant_range_m=500_000.0,
        max_slant_range_m=2_000_000.0,
        num_points=10,
        additional_losses_db=2.0,
    )

    powers = sensitivity["received_powers_dbm"]
    margins = sensitivity["link_margins_db"]

    for i in range(len(powers) - 1):
        assert powers[i] > powers[i + 1]
        assert margins[i] > margins[i + 1]


def test_threshold_uses_unrounded_received_power():
    fspl = calculate_fspl(2.2e9, 1e6)
    exact_eb_n0 = calculate_eb_n0(calculate_c_n0(58 - fspl, 290), 1e6)
    inputs = {
        "tx_power_watts": 10.0,
        "tx_antenna_gain_dbi": 15.0,
        "rx_antenna_gain_dbi": 35.0,
        "frequency_hz": 2.2e9,
        "slant_range_m": 1e6,
        "system_temp_k": 290,
        "bandwidth_hz": 1e6,
        "bit_rate_bps": 1e6,
        "additional_losses_db": 2.0,
    }
    at_threshold = evaluate_link_budget(**inputs, required_eb_n0_db=exact_eb_n0)
    just_below = evaluate_link_budget(**inputs, required_eb_n0_db=exact_eb_n0 + 0.0005)

    assert at_threshold["link_margin_db"] == just_below["link_margin_db"] == 0
    assert at_threshold["is_link_closed"]
    assert not just_below["is_link_closed"]


def test_fspl_increases_by_six_db_on_doubling_frequency_or_distance():
    baseline = calculate_fspl(1e9, 500e3)
    assert calculate_fspl(2e9, 500e3) - baseline == pytest.approx(6.0206, abs=1e-4)
    assert calculate_fspl(1e9, 1e6) - baseline == pytest.approx(6.0206, abs=1e-4)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -float("inf")])
def test_non_finite_inputs_are_rejected(invalid):
    with pytest.raises(ValueError, match="finite"):
        calculate_fspl(invalid, 500e3)
    with pytest.raises(ValueError, match="finite"):
        calculate_thermal_noise(290, invalid)
    with pytest.raises(ValueError, match="finite"):
        calculate_received_power(100, 15, invalid, 2.2e9, 500e3)
    with pytest.raises(ValueError, match="finite"):
        calculate_link_margin(10, invalid)


def test_negative_additional_losses():
    with pytest.raises(ValueError, match="negative"):
        calculate_received_power(100, 15, 30, 2.2e9, 500e3, -2)


@pytest.mark.parametrize(
    ("minimum", "maximum", "points"),
    [
        (0, 1e6, 5),
        (1e6, 1e6, 5),
        (500e3, float("inf"), 5),
        (500e3, 1e6, 1),
        (500e3, 1e6, 2.5),
    ],
)
def test_invalid_distance_sweep(minimum, maximum, points):
    with pytest.raises(ValueError):
        calculate_distance_sensitivity(
            100,
            15,
            30,
            2.2e9,
            290,
            1e6,
            1e6,
            10,
            minimum,
            maximum,
            num_points=points,
        )
