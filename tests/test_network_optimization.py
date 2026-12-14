from dataclasses import replace
from datetime import timedelta

import pytest
from test_ground_station_network import station
from test_mission_performance import MODEM, START, budget, budget_sample

from modules.mission.ground_station_network import (
    GroundStationNetworkAnalysis,
    StationAnalysis,
    StationPass,
)
from modules.mission.mission_performance import analyze_mission_performance
from modules.mission.network_optimization import (
    HandoverPolicy,
    SelectionMetric,
    optimize_ground_station_network,
    optimize_links,
)
from modules.orbit.doppler import analyze_doppler
from modules.orbit.satellite_tracking import TrackingSample


def link(
    name, elevations, *, gross=200, distance=1000, density=40, seconds=(0, 10, 20, 30)
):
    rows = tuple(
        budget_sample(t, elevation=e, carrier_to_density=density)
        for t, e in zip(seconds, elevations, strict=True)
    )
    grid = budget(*(replace(row, slant_range_m=distance * 1000) for row in rows))
    tracking = tuple(
        TrackingSample(
            row.timestamp_utc, None, 0, row.elevation_deg, distance, row.is_visible, 0
        )
        for row in grid.samples
    )
    performance = analyze_mission_performance(grid, MODEM, gross_rate_limit_bps=gross)
    return StationAnalysis(
        station(name),
        tracking,
        analyze_doppler(tracking, uplink_frequency_hz=1e9),
        grid,
        tuple(
            StationPass(row.start_utc, row.end_utc, row.pass_id, row.max_elevation_deg)
            for row in performance.availability.passes
        ),
        performance,
    )


def network(*links):
    return GroundStationNetworkAnalysis(
        tuple(row.timestamp_utc for row in links[0].tracking),
        {item.config.station.name: item for item in links},
    )


def test_overlapping_time_and_transfer_are_counted_once():
    analysis = network(
        link("A", [10, 10, 0, -10]), link("B", [-10, 0, 10, 10], gross=300)
    )
    result = optimize_ground_station_network(analysis)
    assert result.selected_by_timestamp == ("A", "B", "B", "B")
    assert result.available_seconds == result.combined.usable_seconds == 30
    assert len(result.available_intervals) == 1
    assert [interval.duration_seconds for interval in result.overlapping_intervals] == [
        10
    ]
    assert result.availability_percent == 100
    assert result.combined.transferred.bits == pytest.approx(10 * 80 + 20 * 120)
    assert result.contact_improvement_seconds == 10
    assert result.transfer_improvement.bits == pytest.approx(800)
    assert result.opportunities[0].switched
    assert len(result.handovers) == 1


def test_delay_and_dwell_apply_to_switching_but_do_not_extend_lost_contact():
    analysis = network(
        link("A", [10, 10, 0, -10]), link("B", [-10, 0, 10, 10], gross=300)
    )
    result = optimize_ground_station_network(
        analysis,
        HandoverPolicy(
            handover_delay=timedelta(seconds=3),
            minimum_dwell=timedelta(seconds=25),
        ),
    )
    assert result.available_seconds == 30
    assert result.combined.usable_seconds == 27
    assert result.selected_by_timestamp == ("A", "A", None, "B")
    assert result.handovers[0].ready_utc == START + timedelta(seconds=23)
    assert not result.opportunities[0].switched
    assert result.combined.transferred.bits == pytest.approx(20 * 80 + 7 * 120)
    longer = optimize_ground_station_network(
        analysis,
        HandoverPolicy(
            handover_delay=timedelta(seconds=60),
        ),
    )
    assert longer.selected_by_timestamp[-1] is None


@pytest.mark.parametrize(
    ("metric", "expected"),
    [
        (SelectionMetric.ELEVATION, "A"),
        (SelectionMetric.SLANT_RANGE, "B"),
        (SelectionMetric.LINK_MARGIN, "B"),
        (SelectionMetric.THROUGHPUT, "A"),
    ],
)
def test_selection_metrics_and_tie_stability(metric, expected):
    analysis = network(
        link("A", [20] * 4), link("B", [10] * 4, distance=900, density=45)
    )
    result = optimize_ground_station_network(analysis, HandoverPolicy(metric))
    assert result.selected_by_timestamp == (expected,) * 4
    assert not result.handovers
    assert result.opportunities and not any(
        item.switched for item in result.opportunities
    )


def test_no_contact_single_instant_and_misaligned_data():
    analysis = network(link("A", [-20] * 4))
    result = optimize_ground_station_network(analysis)
    assert result.selected_by_timestamp == (None,) * 4
    assert result.available_seconds == result.combined.transferred.bits == 0
    assert optimize_links((), {}).selected_by_timestamp == ()
    instant = optimize_ground_station_network(network(link("A", [20], seconds=(0,))))
    assert instant.selected_by_timestamp == ("A",)
    assert instant.combined.usable_seconds == 0
    with pytest.raises(ValueError, match="timelines"):
        optimize_links(analysis.timestamps_utc[:-1], analysis.stations)
