from dataclasses import replace

import pytest
from itur.models import itu676

from modules.calculations.dynamic_link_budget import LinkStatus, analyze_link_budget
from modules.propagation import UnsupportedPropagation
from modules.propagation.atmospheric_absorption import (
    AtmosphericEnvironment,
    gaseous_attenuation,
    sweep_elevation,
    sweep_frequency,
    sweep_pressure,
    sweep_water_vapor_density,
)
from test_dynamic_link_budget import DOWNLINK, UPLINK, sample


ENV = AtmosphericEnvironment()


def test_p676_reference_values_and_slant_path():
    result = gaseous_attenuation(ENV, 12, 20)
    assert result.oxygen_specific_db_per_km == pytest.approx(0.008698264)
    assert result.water_vapor_specific_db_per_km == pytest.approx(0.009535388)
    assert result.total_specific_db_per_km == pytest.approx(0.018233652)
    reference = itu676.gaseous_attenuation_slant_path(12, 20, 7.5, 1013.25, 288.15)
    assert result.slant_path_db == pytest.approx(reference.value)
    assert result.slant_path_db == pytest.approx(0.172085562)


def test_sweeps_and_model_edges():
    low, high = sweep_frequency(ENV, (12, 60), 20)
    assert 0 < low.slant_path_db < high.slant_path_db
    low, mid, high = sweep_elevation(ENV, 22, (5, 30, 90))
    assert low.slant_path_db > mid.slant_path_db > high.slant_path_db > 0
    assert low.total_specific_db_per_km == high.total_specific_db_per_km
    dry, humid = sweep_water_vapor_density(ENV, 22, 20, (0, 15))
    assert dry.water_vapor_specific_db_per_km == 0 < humid.water_vapor_specific_db_per_km
    low, high = sweep_pressure(ENV, 12, 20, (700, 1013.25))
    assert 0 < low.slant_path_db < high.slant_path_db
    assert all(result.slant_path_db >= 0 for result in sweep_frequency(ENV, (1, 350), 5))


@pytest.mark.parametrize("frequency,elevation", [(0.9, 20), (351, 20), (12, 0), (12, 91), (12, float("nan"))])
def test_unsupported_geometry(frequency, elevation):
    with pytest.raises(UnsupportedPropagation):
        gaseous_attenuation(ENV, frequency, elevation)


@pytest.mark.parametrize(
    "changes",
    [{"pressure_hpa": 0}, {"temperature_k": -1}, {"water_vapor_density_g_m3": -0.1},
     {"station_altitude_km": float("inf")}],
)
def test_invalid_atmospheric_conditions(changes):
    with pytest.raises(ValueError):
        replace(ENV, **changes)


def test_time_dependent_loss_once_and_unsupported_samples():
    grid = [sample(0, elevation=5), sample(10, elevation=2), sample(20, elevation=55)]
    clear = analyze_link_budget(grid, uplink=UPLINK, downlink=DOWNLINK)
    uplink = replace(UPLINK, atmospheric_loss=ENV.slant_loss_db)
    result = analyze_link_budget(grid, uplink=uplink, downlink=DOWNLINK)
    assert result.samples[1].uplink.status == LinkStatus.INVALID
    assert "elevation" in result.samples[1].uplink.error_message
    assert result.passes[0].uplink.available_duration_seconds == 0
    for i in (0, 2):
        before = clear.samples[i].uplink
        after = result.samples[i].uplink
        expected = gaseous_attenuation(ENV, uplink.frequency_hz / 1e9, grid[i].elevation_deg)
        assert after.losses.atmospheric_db == pytest.approx(expected.slant_path_db)
        assert before.metrics.link_margin_db - after.metrics.link_margin_db == pytest.approx(
            expected.slant_path_db
        )
        assert result.samples[i].downlink == clear.samples[i].downlink
