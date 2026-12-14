from dataclasses import replace

import pytest
from itur.models import itu618

from modules.calculations.dynamic_link_budget import LinkStatus, analyze_link_budget
from modules.mission.communication_windows import (
    CommunicationDirection,
    CommunicationRequirements,
    analyze_communication_windows,
)
from modules.propagation import UnsupportedPropagation
from modules.propagation.atmospheric_absorption import AtmosphericEnvironment
from modules.propagation.propagation_model import PropagationModel
from modules.propagation.rain_attenuation import (
    DeterministicRain,
    StatisticalRain,
    rain_specific_attenuation,
)
from test_dynamic_link_budget import DOWNLINK, UPLINK, sample


def test_p838_reference_and_rain_rate_dependence():
    expected = 1.58130839
    assert rain_specific_attenuation(14.25, 26.48052, 31.07699124, 0) == pytest.approx(expected)
    assert rain_specific_attenuation(14.25, 0, 30) == 0
    assert rain_specific_attenuation(14.25, 50, 31.07699124, 0) > expected
    assert rain_specific_attenuation(14.25, 50, 15, 0) > rain_specific_attenuation(14.25, 50, 15, 90)


def test_p618_reference_and_custom_rain_height():
    scenario = StatisticalRain(
        51.5, -0.14, 0.031382984, tilt_deg=0, exceedance_percent=1,
        rain_rate_001_mm_h=26.48052,
    )
    reference = scenario.attenuation_db(14.25, 31.07699124)
    assert reference == pytest.approx(0.495317069)
    assert replace(scenario, rain_height_km=6).attenuation_db(14.25, 31.07699124) > reference
    assert replace(scenario, rain_height_km=0).attenuation_db(14.25, 31.07699124) == 0
    assert replace(scenario, rain_rate_001_mm_h=0).attenuation_db(14.25, 31.07699124) == 0


@pytest.mark.parametrize("elevation", [0.01, 4.99, 5, 25, 40, 90])
@pytest.mark.parametrize("p", [0.001, 0.01, 5])
def test_p618_matches_backend_with_climatology(elevation, p):
    config = StatisticalRain(19.08, 72.88, exceedance_percent=p)
    expected = itu618.rain_attenuation(19.08, 72.88, 20, elevation, hs=0, p=p)
    assert config.attenuation_db(20, elevation) == pytest.approx(expected.value, rel=1e-9)


def test_deterministic_rain_geometry_and_zero_path():
    rain = DeterministicRain(25, 5, station_altitude_km=1)
    zenith = rain.attenuation_db(15, 90)
    assert zenith == pytest.approx(rain_specific_attenuation(15, 25, 90) * 4)
    assert rain.attenuation_db(15, 0.001) > rain.attenuation_db(15, 10) > zenith
    assert replace(rain, rain_rate_mm_h=0).attenuation_db(15, 10) == 0
    assert replace(rain, rain_height_km=1).attenuation_db(15, 10) == 0


@pytest.mark.parametrize("frequency,elevation", [(0.9, 5), (55.1, 5), (20, 0), (20, 91)])
def test_p618_unsupported_conditions(frequency, elevation):
    with pytest.raises(UnsupportedPropagation):
        StatisticalRain(0, 0, rain_rate_001_mm_h=1).attenuation_db(frequency, elevation)


@pytest.mark.parametrize(
    "kwargs",
    [{"tilt_deg": 91}, {"latitude_deg": float("nan")}, {"rain_height_km": -1},
     {"rain_rate_001_mm_h": -1}, {"exceedance_percent": 0}, {"station_altitude_km": float("inf")}],
)
def test_invalid_rain_inputs(kwargs):
    with pytest.raises(ValueError):
        replace(StatisticalRain(0, 0), **kwargs)


def test_propagation_components_count_once_and_change_availability():
    grid = [sample(0, elevation=10), sample(60, elevation=70)]
    model = PropagationModel(AtmosphericEnvironment(), DeterministicRain(0, 4), 1.5)
    clear_config = replace(UPLINK, frequency_hz=20e9, propagation_model=model, additional_losses_db=0)
    dry = analyze_link_budget(grid, uplink=clear_config, downlink=DOWNLINK)
    rain_model = replace(model, rain=DeterministicRain(50, 4))
    wet = analyze_link_budget(
        grid, uplink=replace(clear_config, propagation_model=rain_model), downlink=DOWNLINK
    )
    with pytest.raises(ValueError, match="propagation losses"):
        replace(clear_config, atmospheric_loss=model.atmosphere.slant_loss_db)
    with pytest.raises(ValueError, match="propagation losses"):
        replace(clear_config, additional_losses_db=1)

    for dry_row, wet_row in zip(dry.samples, wet.samples):
        clear = dry_row.uplink
        observed = wet_row.uplink
        loss = observed.propagation
        assert clear.propagation.rain_db == 0
        assert loss.free_space_db == observed.metrics.fspl_db
        assert loss.total_db == pytest.approx(
            loss.free_space_db + loss.gaseous_db + loss.rain_db + 1.5
        )
        assert observed.metrics.total_system_losses_db == pytest.approx(loss.total_db + 2.9)
        assert clear.metrics.link_margin_db - observed.metrics.link_margin_db == pytest.approx(loss.rain_db)
        assert dry_row.downlink == wet_row.downlink

    threshold = dry.samples[0].uplink.metrics.link_margin_db - 0.1
    requirements = CommunicationRequirements(
        required_margin_db=threshold, direction=CommunicationDirection.UPLINK
    )
    assert analyze_communication_windows(dry, requirements).samples[0].feasible
    assert not analyze_communication_windows(wet, requirements).samples[0].feasible


def test_unsupported_rain_sample_is_invalid():
    config = replace(
        UPLINK, additional_losses_db=0,
        propagation_model=PropagationModel(rain=DeterministicRain(10, 4)),
    )
    result = analyze_link_budget([sample(0, elevation=0)], uplink=config, downlink=DOWNLINK)
    assert result.samples[0].uplink.status == LinkStatus.INVALID
    assert result.samples[0].downlink.metrics is not None
