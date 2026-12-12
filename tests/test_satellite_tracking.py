import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from modules.orbit import (
    GroundStation,
    parse_tle,
    propagate_orbit,
    track_orbit_samples,
    track_satellite,
)

# Historical TLE and station from Skyfield's published tracking example.
ISS_LINES = (
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
OBSERVATION = datetime(2014, 1, 23, 11, 18, 7, tzinfo=UTC)
STATION = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=15)
STEP = timedelta(minutes=5)


def test_wgs84_station_height_and_axes():
    station = GroundStation("Equator", 0, 90, 1000)
    assert station.to_skyfield().itrs_xyz.km == pytest.approx(
        (0, 6379.137, 0), abs=1e-8
    )
    below_ellipsoid = GroundStation("Below ellipsoid", 0, 0, -50)
    assert below_ellipsoid.to_skyfield().itrs_xyz.km[0] == pytest.approx(6378.087)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": " "}, "name"),
        ({"latitude_deg": 90.1}, "latitude"),
        ({"latitude_deg": float("nan")}, "latitude"),
        ({"longitude_deg": -181}, "Longitude"),
        ({"longitude_deg": float("inf")}, "Longitude"),
        ({"altitude_m": float("inf")}, "altitude"),
        ({"altitude_m": -7e6}, "altitude"),
        ({"min_elevation_deg": -1}, "Minimum elevation"),
        ({"min_elevation_deg": 91}, "Minimum elevation"),
        ({"min_elevation_deg": float("nan")}, "Minimum elevation"),
    ],
)
def test_invalid_station(changes, message):
    with pytest.raises(ValueError, match=message):
        replace(STATION, **changes)


def test_topocentric_iss_reference():
    tle = parse_tle(*ISS_LINES)
    (sample,) = track_satellite(tle, STATION, OBSERVATION, timedelta(0), STEP)

    assert sample.timestamp_utc == OBSERVATION
    assert sample.error_code == 0
    assert sample.error_message is None
    assert sample.azimuth_deg == pytest.approx(350 + 15 / 60 + 20.4 / 3600, abs=0.0001)
    assert sample.elevation_deg == pytest.approx(16 + 16 / 60 + 32.6 / 3600, abs=0.0001)
    assert sample.slant_range_km == pytest.approx(1168.7, abs=0.05)
    assert sample.is_visible is True
    east, north, up = sample.enu_km
    assert east < 0 < north
    assert up > 0
    assert math.hypot(east, north, up) == pytest.approx(sample.slant_range_km)


def test_tracks_visibility_across_the_sample_grid():
    tle = parse_tle(*ISS_LINES)
    duration = 2 * STEP + timedelta(seconds=10)
    propagated = propagate_orbit(tle, OBSERVATION, duration, STEP)
    result = track_satellite(tle, STATION, OBSERVATION, duration, STEP)

    assert result == track_orbit_samples(iter(propagated), STATION)
    assert [sample.timestamp_utc for sample in result] == [
        OBSERVATION,
        OBSERVATION + STEP,
        OBSERVATION + 2 * STEP,
        OBSERVATION + duration,
    ]
    assert [sample.is_visible for sample in result] == [True, False, False, False]
    assert result[1].elevation_deg > 0  # Above the horizon, below the 15° mask.
    assert result[2].elevation_deg < 0


def test_station_height_and_inclusive_elevation_mask():
    tle = parse_tle(*ISS_LINES)
    states = propagate_orbit(tle, OBSERVATION, timedelta(0), STEP)
    (ground,) = track_orbit_samples(states, STATION)
    (at_mask,) = track_orbit_samples(
        states, replace(STATION, min_elevation_deg=ground.elevation_deg)
    )
    (above_mask,) = track_orbit_samples(
        states, replace(STATION, min_elevation_deg=ground.elevation_deg + 0.001)
    )
    (elevated,) = track_orbit_samples(states, replace(STATION, altitude_m=1000))

    assert at_mask.is_visible is True
    assert above_mask.is_visible is False
    assert elevated.enu_km[:2] == pytest.approx(ground.enu_km[:2])
    assert elevated.enu_km[2] == pytest.approx(ground.enu_km[2] - 1.0)


def test_tracking_preserves_failed_propagation_samples():
    tle = parse_tle(
        "1 28872U 05037B   05333.02012661  .25992681  00000-0  24476-3 0  1534",
        "2 28872  96.4736 157.9986 0303955 244.0492 110.6523 16.46015938 10708",
    )
    hour = timedelta(hours=1)
    states = propagate_orbit(tle, tle.epoch_utc, hour, hour)
    valid, error = track_orbit_samples(states, STATION)

    assert valid.error_code == 0
    assert valid.slant_range_km > 0
    assert error.timestamp_utc == states[1].timestamp_utc
    assert error.error_code == states[1].error_code == 6
    assert error.error_message == states[1].error_message
    assert error.enu_km is None
    assert error.azimuth_deg is None
    assert error.elevation_deg is None
    assert error.slant_range_km is None
    assert error.is_visible is None
    assert track_orbit_samples(states[1:], STATION) == [error]
    assert track_orbit_samples([], STATION) == []
