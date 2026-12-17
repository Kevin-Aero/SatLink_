import math
from dataclasses import replace
from datetime import timedelta
from itertools import pairwise

import pytest
from test_dynamic_link_budget import DOWNLINK
from test_mission_performance import START, _iss_tle

from modules.calculations.dynamic_link_budget import analyze_link_budget
from modules.calculations.orbit_geometry import EARTH_RADIUS_KM, calculate_slant_range
from modules.orbit import OrbitSample, TrackingSample, propagate_orbit
from modules.orbit.coverage_analysis import (
    CoverageLink,
    SphericalCap,
    analyze_orbit_coverage,
    calculate_coverage_footprint,
    coverage_radius_deg,
)


@pytest.mark.parametrize("elevation", [0, 10, 45, 90])
def test_spherical_reference_angle_area_and_fraction(elevation):
    altitude = 550
    e = math.radians(elevation)
    radius = math.acos(EARTH_RADIUS_KM * math.cos(e) / (EARTH_RADIUS_KM + altitude)) - e
    footprint = calculate_coverage_footprint(START, 0, 0, altitude, elevation)
    cap = footprint.geometric
    assert cap.radius_deg == pytest.approx(math.degrees(radius))
    assert cap.area_km2 == pytest.approx(
        2 * math.pi * EARTH_RADIUS_KM**2 * (1 - math.cos(radius))
    )
    assert cap.earth_percent == pytest.approx(50 * (1 - math.cos(radius)))
    assert cap.contains(0, 0)
    assert not cap.contains(0, max(0.01, cap.radius_deg + 1))
    assert footprint.communication is None and not footprint.communication_modeled


@pytest.mark.parametrize(
    ("latitude", "longitude", "pole"),
    [
        (0, 179, None),
        (85, 179, 90),
        (-85, -179, -90),
        (90, 38, 90),
        (-90, 38, -90),
    ],
)
def test_antimeridian_and_polar_rings_are_closed_and_bounded(latitude, longitude, pole):
    cap = SphericalCap(latitude, longitude, 20)
    rings = cap.polygons()
    assert len(rings) >= 2
    assert any(x == -180 for ring in rings for x, _ in ring)
    assert any(x == 180 for ring in rings for x, _ in ring)
    for ring in rings:
        assert ring[0] == ring[-1]
        assert all(-180 <= lon <= 180 and -90 <= lat <= 90 for lon, lat in ring)
        assert all(abs(a[0] - b[0]) <= 180 for a, b in pairwise(ring))
    assert cap.to_geojson()["type"] == "MultiPolygon"
    if pole:
        assert cap.contains(pole, 0)
        assert any(y == pole for ring in rings for _, y in ring)


def test_fixed_loss_link_uses_existing_budget_and_range_ratio():
    altitude = 550
    link = replace(DOWNLINK, tx_power_watts=1000)
    row = TrackingSample(START, None, 0, 90, altitude, True, 0)
    zenith = (
        analyze_link_budget((row,), uplink=link, downlink=link)
        .samples[0]
        .downlink.metrics
    )
    requested_margin = zenith.link_margin_db - 20 * math.log10(2)
    footprint = calculate_coverage_footprint(
        START,
        0,
        179,
        altitude,
        communication=CoverageLink(link, requested_margin),
    )
    assert footprint.communication_modeled
    radius = footprint.communication.radius_deg
    assert calculate_slant_range(altitude, radius) == pytest.approx(2 * altitude)
    assert radius < footprint.geometric.radius_deg
    no_signal = calculate_coverage_footprint(
        START,
        0,
        179,
        altitude,
        communication=CoverageLink(link, zenith.link_margin_db + 1),
    )
    assert no_signal.communication_modeled and no_signal.communication is None
    with pytest.raises(ValueError, match="fixed losses"):
        CoverageLink(replace(link, atmospheric_loss=lambda *_: 1))


def test_propagated_coverage_keeps_errors_and_uses_geocentric_altitude():
    good = propagate_orbit(_iss_tle(), START, timedelta(0), timedelta(seconds=1))[0]
    failed = OrbitSample(
        START + timedelta(seconds=1), None, None, None, None, 6, "decayed"
    )
    first, second = analyze_orbit_coverage((good, failed), 10)
    assert first.altitude_km == pytest.approx(
        math.hypot(*good.position_teme_km) - EARTH_RADIUS_KM
    )
    assert first.geometric.radius_deg == coverage_radius_deg(first.altitude_km, 10)
    assert first.geometric.longitude_deg == pytest.approx(good.longitude_deg)
    assert second.geometric is None and second.error_message == "decayed"
    with pytest.raises(ValueError, match="positive"):
        coverage_radius_deg(0, 10)
