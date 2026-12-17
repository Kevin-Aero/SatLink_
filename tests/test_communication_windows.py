from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from modules.calculations.dynamic_link_budget import (
    AntennaConfig,
    DirectionSample,
    DynamicLinkBudget,
    LinkBudgetSample,
    LinkConfig,
    LinkMetrics,
    LinkStatus,
)
from modules.mission.communication_windows import (
    CommunicationDirection,
    CommunicationRequirements,
    ConstraintStatus,
    LimitingFactor as Factor,
    PassRanking,
    analyze_communication_windows,
    rank_passes,
    simulate_communication_windows,
)
from modules.orbit.doppler import CarrierSample, DopplerSample
from modules.orbit.ground_station import GroundStation
from modules.orbit.tle_parser import parse_tle

START = datetime(2014, 1, 23, 11, 12, tzinfo=UTC)


def when(seconds):
    return START + timedelta(seconds=seconds)


def budget(seconds, *, elevation=20, uplink=5, downlink=5, error=0):
    def direction(margin):
        metrics = LinkMetrics(*([0.0] * 10), link_margin_db=margin)
        return (
            DirectionSample(LinkStatus.INVALID)
            if margin is None
            else DirectionSample(LinkStatus.AVAILABLE, metrics)
        )

    return LinkBudgetSample(
        when(seconds),
        elevation,
        1000,
        False,
        direction(uplink),
        direction(downlink),
        error,
    )


def doppler(seconds, *, uplink=0, downlink=0, error=0):
    def carrier(shift):
        return CarrierSample(shift, 1e9 + shift, None, shift, False)

    return DopplerSample(
        when(seconds),
        0,
        carrier(uplink) if uplink is not None else None,
        carrier(downlink) if downlink is not None else None,
        error,
        None,
    )


def analyze(
    samples, *, shifts=(), direction=CommunicationDirection.BIDIRECTIONAL, **kwargs
):
    report = analyze_communication_windows(
        DynamicLinkBudget(tuple(samples), ()),
        CommunicationRequirements(direction=direction, **kwargs),
        doppler_samples=shifts,
    )
    stats = report.statistics
    assert 0 <= stats.usable_communication_seconds <= stats.geometric_visibility_seconds
    assert stats.geometric_visibility_seconds <= stats.simulation_duration_seconds
    assert sum(
        row.duration_seconds for row in (*report.windows, *report.unavailable_intervals)
    ) == pytest.approx(stats.simulation_duration_seconds)
    for contact in report.passes:
        for window in contact.windows:
            assert window.pass_id == contact.pass_id
            assert (
                contact.start_utc
                <= window.start_utc
                < window.end_utc
                <= contact.end_utc
            )
    return report


def test_continuous_communication_includes_equal_thresholds_and_both_edges():
    report = analyze(
        [budget(t, elevation=10, uplink=3) for t in (0, 2, 21)],
        shifts=[doppler(t, downlink=-100) for t in (21, 0, 2)],
        minimum_elevation_deg=10,
        required_margin_db=3,
        doppler_tolerance_hz=100,
    )
    (window,) = report.windows
    assert (window.start_utc, window.end_utc) == (when(0), when(21))
    assert window.partial_start and window.partial_end
    assert window.worst_case_margin_db == 3
    assert all(point.feasible for point in report.samples)
    assert not report.unavailable_intervals
    stats = report.statistics
    assert stats.geometric_availability_percent == 100
    assert stats.communication_availability_percent == 100
    assert stats.usable_geometric_contact_percent == 100
    assert stats.average_window_seconds == stats.longest_window_seconds == 21


@pytest.mark.parametrize("elevation,uplink,geometric", [(0, 5, 0), (20, -5, 12)])
def test_no_usable_windows(elevation, uplink, geometric):
    report = analyze(
        [budget(t, elevation=elevation, uplink=uplink) for t in (0, 12)],
        minimum_elevation_deg=10,
    )
    assert report.windows == ()
    assert report.statistics.geometric_visibility_seconds == geometric
    assert report.statistics.communication_availability_percent == 0
    assert report.statistics.usable_geometric_contact_percent == 0
    assert report.statistics.average_window_seconds is None
    assert report.statistics.longest_window_seconds is None


@pytest.mark.parametrize("count", [0, 1])
def test_single_instant_and_empty_runs_have_no_contact_duration(count):
    report = analyze([budget(0)][:count])
    assert len(report.samples) == count
    assert report.statistics.simulation_duration_seconds == 0
    assert report.passes == report.windows == report.unavailable_intervals == ()


def test_irregular_spacing_splits_one_pass_and_weights_durations():
    report = analyze(
        [
            budget(0, uplink=4),
            budget(10, uplink=-4),
            budget(30, uplink=4),
            budget(32, elevation=0),
        ],
        minimum_elevation_deg=10,
    )
    (contact,) = report.passes
    assert contact.windows == report.windows
    first, second = contact.windows
    assert (first.start_utc, first.end_utc) == (when(0), when(5))
    assert first.partial_start and not first.partial_end
    assert (second.start_utc, second.end_utc) == (when(20), when(31))
    assert not second.partial_start and not second.partial_end
    assert all(window.worst_case_margin_db == 0 for window in contact.windows)
    stats = report.statistics
    assert stats.geometric_visibility_seconds == 31
    assert stats.usable_communication_seconds == 16
    assert stats.geometric_availability_percent == pytest.approx(100 * 31 / 32)
    assert stats.communication_availability_percent == 50
    assert stats.usable_geometric_contact_percent == pytest.approx(100 * 16 / 31)
    assert stats.average_window_seconds == 8
    assert stats.longest_window_seconds == 11


def test_crossings_change_limiting_factors_independently():
    report = analyze(
        [budget(0, elevation=0, uplink=-3), budget(12, elevation=30, uplink=1)],
        shifts=[doppler(0, downlink=25), doppler(12, downlink=-5)],
        minimum_elevation_deg=10,
        doppler_tolerance_hz=10,
    )
    assert report.samples[0].limiting_factors == (
        Factor.BELOW_ELEVATION_MASK,
        Factor.INSUFFICIENT_UPLINK_MARGIN,
        Factor.EXCESSIVE_DOWNLINK_DOPPLER,
    )
    assert [
        (row.start_utc, row.end_utc, row.pass_id, row.limiting_factors)
        for row in report.unavailable_intervals
    ] == [
        (when(0), when(4), None, report.samples[0].limiting_factors),
        (
            when(4),
            when(6),
            1,
            (
                Factor.INSUFFICIENT_UPLINK_MARGIN,
                Factor.EXCESSIVE_DOWNLINK_DOPPLER,
            ),
        ),
        (when(6), when(9), 1, (Factor.INSUFFICIENT_UPLINK_MARGIN,)),
    ]
    (window,) = report.windows
    assert window.start_utc == when(9)
    assert window.partial_end


def test_signed_doppler_can_open_window_between_two_infeasible_samples():
    report = analyze(
        [budget(0), budget(12)],
        shifts=[doppler(0, downlink=30), doppler(12, downlink=-30)],
        direction=CommunicationDirection.DOWNLINK,
        doppler_tolerance_hz=10,
    )
    assert all(not sample.feasible for sample in report.samples)
    (window,) = report.windows
    assert (window.start_utc, window.end_utc) == (when(4), when(8))
    assert not window.partial_start and not window.partial_end


def test_bidirectional_margin_intersection_can_also_open_between_samples():
    report = analyze(
        [budget(0, uplink=-4, downlink=8), budget(12, uplink=8, downlink=-4)]
    )
    (window,) = report.windows
    assert (window.start_utc, window.end_utc) == (when(4), when(8))
    assert window.worst_case_margin_db == pytest.approx(0)


@pytest.mark.parametrize(
    "direction,usable",
    [
        (CommunicationDirection.UPLINK, 10),
        (CommunicationDirection.DOWNLINK, 0),
        (CommunicationDirection.BIDIRECTIONAL, 0),
    ],
)
def test_only_required_directions_are_enforced(direction, usable):
    report = analyze(
        [budget(0, downlink=None), budget(10, downlink=None)],
        shifts=[doppler(0, downlink=None), doppler(10, downlink=None)],
        direction=direction,
        doppler_tolerance_hz=0,
    )
    assert report.statistics.usable_communication_seconds == usable
    if not usable:
        assert report.samples[0].limiting_factors == (
            Factor.INVALID_DOWNLINK_BUDGET,
            Factor.INVALID_DOWNLINK_DOPPLER,
        )
        assert any(
            check.status == ConstraintStatus.UNKNOWN
            for check in report.samples[0].constraints
        )


def test_missing_data_blocks_interpolation_and_propagation_gaps_split_passes():
    report = analyze(
        [
            budget(0),
            budget(2),
            budget(5, error=6),
            budget(8),
            budget(10),
            budget(12, downlink=float("nan")),
            budget(14),
            budget(16),
        ],
        shifts=[doppler(t, error=int(t == 10)) for t in (0, 2, 5, 8, 10, 16)]
        + [doppler(14)],
        doppler_tolerance_hz=50,
    )
    assert [(row.start_utc, row.end_utc) for row in report.passes] == [
        (when(0), when(2)),
        (when(8), when(16)),
    ]
    assert [window.duration_seconds for window in report.windows] == [2, 2]
    assert Factor.INVALID_PROPAGATION in report.samples[2].limiting_factors
    assert Factor.INVALID_DOWNLINK_BUDGET in report.samples[5].limiting_factors
    assert Factor.INVALID_UPLINK_DOPPLER in report.samples[5].limiting_factors
    assert report.statistics.geometric_visibility_seconds == 10


@pytest.mark.parametrize("direction", list(CommunicationDirection))
def test_no_doppler_is_needed_if_disabled(direction):
    report = analyze([budget(0), budget(3)], direction=direction)
    assert report.statistics.usable_communication_seconds == 3


def test_duplicate_unordered_and_naive_timestamps_are_rejected():
    for rows in (
        [budget(2), budget(1)],
        [budget(2), budget(2)],
        [replace(budget(0), timestamp_utc=when(0).replace(tzinfo=None))],
    ):
        with pytest.raises(ValueError, match="timestamps"):
            analyze(rows)
    with pytest.raises(ValueError, match="unique"):
        analyze([budget(0)], shifts=[doppler(0), doppler(0)], doppler_tolerance_hz=1)


def test_timezone_normalization_joins_doppler_by_instant():
    india = timezone(timedelta(hours=5, minutes=30))
    report = analyze(
        [replace(budget(0), timestamp_utc=when(0).astimezone(india)), budget(2)],
        shifts=[doppler(0), doppler(2)],
        doppler_tolerance_hz=5,
    )
    assert report.samples[0].timestamp_utc.tzinfo is UTC
    assert report.statistics.usable_communication_seconds == 2


def test_ranking_metrics_and_missing_margin_order():
    report = analyze(
        [
            budget(0, uplink=3),
            budget(10, uplink=3),
            budget(12, elevation=0, uplink=3),
            budget(20, elevation=30, uplink=-9),
            budget(50, elevation=30, uplink=1),
            budget(52, elevation=0, uplink=1),
            budget(60, elevation=60, uplink=-5),
            budget(70, elevation=60, uplink=-5),
        ],
        minimum_elevation_deg=10,
    )
    expected = {
        PassRanking.USABLE_DURATION: [1, 2, 3],
        PassRanking.WORST_CASE_MARGIN: [1, 2, 3],
        PassRanking.MAX_ELEVATION: [3, 2, 1],
        PassRanking.TOTAL_CONTACT_DURATION: [2, 3, 1],
    }
    for criterion, pass_ids in expected.items():
        assert [
            row.pass_id for row in rank_passes(reversed(report.passes), criterion)
        ] == pass_ids
    assert report.passes[-1].worst_case_margin_db is None


def test_rank_ties_favor_earlier_contacts():
    contacts = [
        analyze([budget(start), budget(start + 2)]).passes[0] for start in (10, 0)
    ]
    assert rank_passes(contacts) == tuple(reversed(contacts))


def test_end_to_end_from_tle_and_independent_carriers():
    tle = parse_tle(
        "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
        "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
    )
    station = GroundStation("Equator", 0, 0)
    up = LinkConfig(10, 2e9, AntennaConfig(35), AntennaConfig(35), 290, 1e6, 1e5, 6)
    down = replace(up, frequency_hz=4e9)
    loose = simulate_communication_windows(
        tle,
        station,
        START,
        timedelta(days=1),
        timedelta(seconds=60),
        uplink=up,
        downlink=down,
    )
    tight = simulate_communication_windows(
        tle,
        station,
        START,
        timedelta(days=1),
        timedelta(seconds=60),
        uplink=up,
        downlink=down,
        requirements=CommunicationRequirements(doppler_tolerance_hz=2500),
    )
    assert len(loose.passes) > 1
    assert (
        0
        < tight.statistics.usable_communication_seconds
        < (loose.statistics.usable_communication_seconds)
    )
    assert (
        tight.statistics.geometric_visibility_seconds
        == loose.statistics.geometric_visibility_seconds
    )
