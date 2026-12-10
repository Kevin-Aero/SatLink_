import pytest

from modules.calculations.link_budget import (
    calculate_distance_sensitivity,
    calculate_effective_eirp,
    calculate_half_power_beamwidth,
    calculate_parabolic_gain,
    calculate_pointing_loss,
    calculate_received_power,
    evaluate_link_budget,
)

FREQUENCY_HZ = 2_997_924_580.0  # Wavelength of 0.1 m.


def test_one_metre_dish_reference():
    gain = calculate_parabolic_gain(1.0, FREQUENCY_HZ, 0.65)
    beamwidth = calculate_half_power_beamwidth(1.0, FREQUENCY_HZ)

    assert gain == pytest.approx(28.07, abs=0.005)
    assert beamwidth == pytest.approx(7.0)
    assert calculate_pointing_loss(0.0, beamwidth) == 0.0
    loss = calculate_pointing_loss(beamwidth / 2, beamwidth)
    assert loss == pytest.approx(3.0)
    assert calculate_effective_eirp(20.0, gain, 1.0, loss) == pytest.approx(
        44.07, abs=0.005
    )


@pytest.mark.parametrize(
    ("diameter", "frequency"), [(2.0, FREQUENCY_HZ), (1.0, 2 * FREQUENCY_HZ)]
)
def test_dish_diameter_and_frequency_scaling(diameter, frequency):
    gain = calculate_parabolic_gain(diameter, frequency, 1.0)
    baseline = calculate_parabolic_gain(1.0, FREQUENCY_HZ, 1.0)
    assert gain - baseline == pytest.approx(6.0206, abs=0.0001)
    assert calculate_half_power_beamwidth(diameter, frequency) == pytest.approx(3.5)


@pytest.mark.parametrize("bad_input", [0.0, -1.0, float("inf"), float("nan")])
def test_nonpositive_or_nonfinite_dish_inputs(bad_input):
    with pytest.raises(ValueError):
        calculate_parabolic_gain(bad_input, FREQUENCY_HZ, 0.65)
    with pytest.raises(ValueError):
        calculate_half_power_beamwidth(1.0, bad_input)
    with pytest.raises(ValueError):
        calculate_pointing_loss(0.5, bad_input)


@pytest.mark.parametrize("efficiency", [0.0, 1.01, 65.0, float("nan")])
def test_invalid_efficiency(efficiency):
    with pytest.raises(ValueError, match="efficiency"):
        calculate_parabolic_gain(1.0, FREQUENCY_HZ, efficiency)


@pytest.mark.parametrize("offset", [-1.0, 181.0, float("nan")])
def test_invalid_pointing_error(offset):
    with pytest.raises(ValueError, match="Pointing error"):
        calculate_pointing_loss(offset, 7.0)


@pytest.mark.parametrize(
    "losses", [{"tx_losses_db": -1.0}, {"pointing_loss_db": float("inf")}]
)
def test_invalid_eirp_losses(losses):
    with pytest.raises(ValueError):
        calculate_effective_eirp(20.0, 28.0, **losses)


def test_antenna_losses_propagate_through_budget_margin_and_sweep():
    gain = calculate_parabolic_gain(1.0, FREQUENCY_HZ, 0.65)
    beamwidth = calculate_half_power_beamwidth(1.0, FREQUENCY_HZ)
    losses = {
        "tx_losses_db": 2.0,
        "pointing_loss_db": calculate_pointing_loss(beamwidth / 2, beamwidth),
    }
    radio = {
        "tx_power_watts": 100.0,
        "tx_antenna_gain_dbi": gain,
        "rx_antenna_gain_dbi": 30.0,
        "frequency_hz": FREQUENCY_HZ,
        "additional_losses_db": 1.0,
    }
    receiver = {"system_temp_k": 290, "bandwidth_hz": 1e6, "bit_rate_bps": 1e6}
    distance = {"slant_range_m": 500e3}

    ideal_power = calculate_received_power(**radio, **distance)
    actual_power = calculate_received_power(**radio, **distance, **losses)
    for key in ("eirp_dbw", "received_power_dbw", "received_power_dbm"):
        assert ideal_power[key] - actual_power[key] == pytest.approx(5.0)
    assert ideal_power["total_losses_db"] == actual_power["total_losses_db"]

    baseline = evaluate_link_budget(
        **radio, **receiver, **distance, required_eb_n0_db=0.0
    )
    threshold = baseline["eb_n0_db"] - 2.5
    ideal = evaluate_link_budget(
        **radio, **receiver, **distance, required_eb_n0_db=threshold
    )
    actual = evaluate_link_budget(
        **radio, **receiver, **distance, required_eb_n0_db=threshold, **losses
    )
    assert ideal["link_margin_db"] == pytest.approx(2.5)
    assert actual["link_margin_db"] == pytest.approx(-2.5)
    assert ideal["is_link_closed"] is True
    assert actual["is_link_closed"] is False

    sweep = calculate_distance_sensitivity(
        **radio,
        **receiver,
        required_eb_n0_db=threshold,
        min_slant_range_m=500e3,
        max_slant_range_m=1e6,
        num_points=2,
        **losses,
    )
    assert sweep["received_powers_dbm"][0] == actual["received_power_dbm"]
    assert sweep["link_margins_db"][0] == actual["link_margin_db"]
