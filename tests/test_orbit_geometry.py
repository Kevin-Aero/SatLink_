import math
from itertools import pairwise

import pytest

from modules.calculations.orbit_geometry import (
    EARTH_RADIUS_KM,
    calculate_slant_range,
    slant_range_at_elevation,
)


def test_zenith_range():
    assert calculate_slant_range(500, 0) == pytest.approx(500, abs=1e-6)


def test_horizon_range():
    R = EARTH_RADIUS_KM
    h = 500

    horizon_angle = math.degrees(math.acos(R / (R + h)))

    expected = math.sqrt(h * (2 * R + h))

    assert calculate_slant_range(h, horizon_angle) == pytest.approx(expected, abs=1e-6)


def test_range_increases_with_separation():
    assert calculate_slant_range(500, 10) > calculate_slant_range(500, 0)


def test_negative_altitude():
    with pytest.raises(ValueError):
        calculate_slant_range(-500, 10)


def test_invalid_separation_angle():
    with pytest.raises(ValueError):
        calculate_slant_range(500, 190)


@pytest.mark.parametrize("altitude", [1e-12, 500, 35786])
def test_elevation_range_endpoints_and_monotonicity(altitude):
    ranges = [slant_range_at_elevation(altitude, angle) for angle in [0, 10, 45, 90]]
    assert ranges[0] == pytest.approx(
        math.sqrt(altitude * (2 * EARTH_RADIUS_KM + altitude))
    )
    assert ranges[-1] == pytest.approx(altitude, rel=1e-12, abs=0.0)
    assert calculate_slant_range(altitude, 0) == altitude
    assert all(first > second for first, second in pairwise(ranges))


@pytest.mark.parametrize("angle", [-1, 91, float("nan"), float("inf")])
def test_invalid_elevation(angle):
    with pytest.raises(ValueError, match="Elevation"):
        slant_range_at_elevation(500, angle)


@pytest.mark.parametrize("altitude", [0, float("nan"), float("inf")])
def test_invalid_altitude_at_elevation(altitude):
    with pytest.raises(ValueError, match="altitude"):
        slant_range_at_elevation(altitude, 10)
