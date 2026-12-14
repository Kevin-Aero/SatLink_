from datetime import timedelta

import numpy as np
import pytest
from test_ground_station_network import DURATION, LINK, STEP, station
from test_mission_performance import START, _iss_tle
from test_network_optimization import link, network

from modules.mission import constellation_analysis
from modules.mission.constellation_analysis import (
    CoverageLocation,
    GeographicGrid,
    analyze_constellation,
    simulate_constellation,
)
from modules.mission.ground_station_network import GroundStationNetwork
from modules.mission.network_optimization import HandoverPolicy, SelectionMetric
from modules.orbit import OrbitSample
from modules.orbit.coverage_analysis import (
    CoverageFootprint,
    CoverageLink,
    SphericalCap,
)
from modules.orbit.multi_satellite import (
    MultiSatelliteAnalysis,
    SatelliteAnalysis,
    SatelliteConfig,
)


def test_equal_area_grid_identical_and_disjoint_caps():
    grid = GeographicGrid(180, 360)
    a = SphericalCap(0, 0, 30)
    b = SphericalCap(0, 180, 30)
    overlapping = grid.coverage_counts((a, a))
    disjoint = grid.coverage_counts((a, b))
    assert np.count_nonzero(overlapping) / grid.cell_count == pytest.approx(
        a.earth_fraction, abs=0.001
    )
    assert np.array_equal(overlapping > 0, overlapping == 2)
    assert np.count_nonzero(disjoint) / grid.cell_count == pytest.approx(
        2 * a.earth_fraction, abs=0.001
    )
    assert disjoint.max() == 1
    assert grid.latitude_edges_deg[[0, -1]].tolist() == [-90, 90]
    assert grid.longitude_edges_deg[[0, -1]].tolist() == [-180, 180]


def test_constellation_links_and_location_revisits_with_known_and_unknown_gaps(
    monkeypatch,
):
    seconds = (0, 10, 20, 30, 40, 50, 60, 70, 80)
    timestamps = tuple(START + timedelta(seconds=t) for t in seconds)
    alpha = link("Station", [10, 10, 0, -10, -10, -10, -10, -10, -10], seconds=seconds)
    beta = link(
        "Station", [-10, 0, 10, 10, 0, -10, -10, -10, -10], gross=300, seconds=seconds
    )
    trajectories = {
        "A": (0, 0, 20, 20, 20, 0, 0, 20, 20),
        "B": (0, 0, 20, 20, 20, 0, 0, None, 20),
    }
    reports = {}
    tles = _iss_tle()
    for i, (key, report) in enumerate(zip(trajectories, (alpha, beta), strict=True)):
        orbit = tuple(
            OrbitSample(when, (float(i), 0, 0), (0, 0, 0), 0, 0, 0)
            for when in timestamps
        )
        reports[key] = SatelliteAnalysis(
            SatelliteConfig(key, tles), orbit, network(report), 0
        )
    fleet = MultiSatelliteAnalysis(
        timestamps, reports, {"Station": {"A": alpha, "B": beta}}
    )

    def footprint(orbit, _elevation, *, communication):
        pattern = trajectories["AB"[int(orbit[0].position_teme_km[0])]]
        rows = []
        for when, separation in zip(timestamps, pattern, strict=True):
            cap = SphericalCap(0, separation, 10) if separation is not None else None
            rf = (
                SphericalCap(0, separation, 5)
                if cap and communication is not None
                else None
            )
            rows.append(
                CoverageFootprint(when, 550, cap, rf, communication is not None)
            )
        return tuple(rows)

    monkeypatch.setattr(constellation_analysis, "analyze_orbit_coverage", footprint)
    report = analyze_constellation(
        fleet,
        locations=(CoverageLocation("Target", 0, 0),),
        coverage_links={"A": CoverageLink(LINK.downlink)},
        grid=GeographicGrid(60, 120),
    )
    assert report.geographic_snapshots[0].geometric.overlap_percent > 0
    assert (
        report.geographic_snapshots[0].geometric.overlap_percent
        == report.geographic_snapshots[0].geometric.union_percent
    )
    assert report.geographic_snapshots[7].geometric.missing_satellites == 1
    assert (
        report.geographic_snapshots[0].communication.union_percent
        < report.geographic_snapshots[0].geometric.union_percent
    )
    assert (
        report.geographic_mission.ever_covered_percent
        > report.geographic_mission.peak_union_percent
    )
    assert report.coverage_grid_at(START).max() == 2
    assert report.coverage_grid_at(START, communication=True).max() == 1

    location = report.locations["Target"].geometric
    assert [window.duration_seconds for window in location.continuous_visibility] == [
        15,
        20,
    ]
    assert location.revisit_intervals_seconds == (45,)
    assert location.maximum_gap_seconds == 30
    assert location.unobserved_intervals[0].start_utc == START + timedelta(seconds=65)
    assert location.unobserved_intervals[0].duration_seconds == 15
    assert location.visible_at_samples[-2:] == (None, False)
    assert report.locations["Target"].communication.covered_seconds == pytest.approx(
        27.5
    )

    radio = report.stations["Station"].communication
    assert radio.available_seconds == report.communication.available_seconds == 40
    assert radio.selected_by_timestamp[:4] == ("A", "B", "B", "B")
    assert report.contact_improvement_seconds == 10
    assert report.transfer_improvement_bits == pytest.approx(800)
    assert report.communication.combined.transferred.bits == pytest.approx(4400)


def test_end_to_end_constellation_with_identical_orbits_and_no_duplicate_transfer():
    fleet = (SatelliteConfig("A", _iss_tle()), SatelliteConfig("B", _iss_tle()))
    result = simulate_constellation(
        fleet,
        GroundStationNetwork((station("Bluffton"),)),
        START,
        DURATION,
        STEP,
        locations=(CoverageLocation("Bluffton", 40.9, -83.9),),
        policy=HandoverPolicy(metric=SelectionMetric.LINK_MARGIN),
    )
    assert result.stations["Bluffton"].communication.available_seconds > 0
    assert result.communication.combined.transferred.bits > 0
    assert result.transfer_improvement_bits == pytest.approx(0)
    assert result.contact_improvement_seconds == pytest.approx(0)
    assert result.locations["Bluffton"].geometric.covered_seconds > 0
    assert result.geographic_snapshots[0].geometric.union_percent > 0
    assert (
        result.geographic_snapshots[0].geometric.overlap_percent
        == result.geographic_snapshots[0].geometric.union_percent
    )
    assert result.communication_coverage_mission is None
    with pytest.raises(ValueError, match="cell evaluations"):
        analyze_constellation(result.fleet, max_grid_evaluations=1)
