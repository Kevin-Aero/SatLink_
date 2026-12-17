from dataclasses import replace
from datetime import timedelta, timezone

import pytest
from test_ground_station_network import LINK, station
from test_mission_performance import START, _iss_tle
from test_orbit_propagator import VANGUARD_1, VANGUARD_2

from modules.mission.ground_station_network import GroundStationNetwork
from modules.orbit import OrbitSample, multi_satellite, parse_tle, propagate_orbit
from modules.orbit.multi_satellite import (
    SatelliteConfig,
    SimulationLimits,
    simulate_multi_satellite,
)


def fleet():
    return (
        SatelliteConfig("ISS", _iss_tle()),
        SatelliteConfig("Vanguard", parse_tle(VANGUARD_1, VANGUARD_2)),
    )


def test_multiple_satellites_and_stations_reuse_utc_grid_and_override_rf():
    iss, vanguard = fleet()
    override = replace(LINK, downlink=replace(LINK.downlink, frequency_hz=1e9))
    configs = (replace(iss, station_links={"East": override}), vanguard)
    network = GroundStationNetwork((station("West"), station("East", lon=-82)))
    duration, step = timedelta(seconds=11), timedelta(seconds=5)
    start_offset = START.astimezone(timezone(timedelta(hours=5, minutes=30)))
    result = simulate_multi_satellite(configs, network, start_offset, duration, step)
    assert result.timestamps_utc == tuple(
        START + timedelta(seconds=t) for t in (0, 5, 10, 11)
    )
    for sat in configs:
        item = result.satellites[sat.satellite_id]
        assert item.orbit == tuple(propagate_orbit(sat.tle, START, duration, step))
        for name in result.stations:
            assert (
                result.stations[name][sat.satellite_id] is item.network.stations[name]
            )
    assert (
        result.satellites["ISS"].orbit[0].position_teme_km
        != result.satellites["Vanguard"].orbit[0].position_teme_km
    )
    assert result.stations["East"]["ISS"].config.link == override
    assert result.stations["West"]["ISS"].config.link == LINK


def test_failed_satellites_and_epochs_remain_local(monkeypatch):
    iss, other = fleet()
    real = multi_satellite._propagate_timeline

    def propagate(tle, timestamps, dates):
        if tle == other.tle:
            raise RuntimeError("SGP4 rejected orbit")
        orbit = real(tle, timestamps, dates)
        orbit[1] = OrbitSample(timestamps[1], None, None, None, None, 6, "decayed")
        return orbit

    monkeypatch.setattr(multi_satellite, "_propagate_timeline", propagate)
    result = simulate_multi_satellite(
        (iss, other),
        GroundStationNetwork((station("West"),)),
        START,
        timedelta(seconds=10),
        timedelta(seconds=5),
    )
    assert result.satellites["Vanguard"].error_message == "SGP4 rejected orbit"
    assert (
        tuple(row.timestamp_utc for row in result.satellites["Vanguard"].orbit)
        == result.timestamps_utc
    )
    assert result.stations["West"]["Vanguard"] is None
    assert result.satellites["ISS"].failed_epochs == 1
    tracking = result.stations["West"]["ISS"].tracking
    assert [row.error_code for row in tracking] == [0, 6, 0]
    assert not result.stations["West"]["ISS"].performance.availability.windows


def test_limits_and_unknown_stations_fail_before_propagation(monkeypatch):
    def unreachable(*args):
        pytest.fail("Unexpected propagation")

    monkeypatch.setattr(multi_satellite, "_propagate_timeline", unreachable)
    network = GroundStationNetwork((station("West"), station("East")))
    duration, step = timedelta(seconds=10), timedelta(seconds=6)
    with pytest.raises(ValueError, match="exceeding the limit"):
        simulate_multi_satellite(
            fleet(),
            network,
            START,
            duration,
            step,
            limits=SimulationLimits(max_link_samples=11),
        )
    with pytest.raises(ValueError, match="Unknown station"):
        satellite = replace(fleet()[0], station_links={"Missing": LINK})
        simulate_multi_satellite((satellite,), network, START, duration, step)
    with pytest.raises(ValueError, match="uniquely identified"):
        simulate_multi_satellite(
            (fleet()[0], fleet()[0]), network, START, duration, step
        )
