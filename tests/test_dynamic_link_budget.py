from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from math import log10, pi

import pytest

from modules.calculations.dynamic_link_budget import (
    AntennaConfig,
    LinkConfig,
    LinkStatus,
    ParabolicDish,
    PointingModel,
    analyze_link_budget,
    simulate_link_budget,
)
from modules.calculations.link_budget import (
    calculate_half_power_beamwidth,
    calculate_parabolic_gain,
    calculate_pointing_loss,
    evaluate_link_budget,
)
from modules.orbit import GroundStation, TrackingSample, parse_tle, track_satellite

START = datetime(2014, 1, 23, 11, 12, tzinfo=UTC)
UPLINK = LinkConfig(
    tx_power_watts=10,
    frequency_hz=2.2e9,
    tx_antenna=AntennaConfig(26, cable_loss_db=1.5, pointing=0.4),
    rx_antenna=AntennaConfig(12, cable_loss_db=0.7, pointing=0.3),
    system_temp_k=290,
    bandwidth_hz=1e6,
    bit_rate_bps=2e5,
    required_eb_n0_db=7,
    additional_losses_db=0.6,
)
DOWNLINK = replace(UPLINK, frequency_hz=4.4e9, tx_power_watts=2, bit_rate_bps=1e6)


def sample(seconds, distance=1000, *, elevation=20.0, visible=True, error=0):
    return TrackingSample(
        timestamp_utc=START + timedelta(seconds=seconds),
        enu_km=None,
        azimuth_deg=42.0,
        elevation_deg=elevation,
        slant_range_km=distance,
        is_visible=visible,
        error_code=error,
        error_message="Satellite has decayed." if error else None,
    )


def test_static_agreement_units_and_complete_loss_accounting():
    (observed,) = analyze_link_budget(
        [sample(0)], uplink=UPLINK, downlink=DOWNLINK
    ).samples
    metrics = observed.uplink.metrics
    static = evaluate_link_budget(
        10,
        26,
        12,
        2.2e9,
        1e6,
        290,
        1e6,
        2e5,
        7,
        additional_losses_db=0.7 + 0.3 + 0.6,
        tx_losses_db=1.5,
        pointing_loss_db=0.4,
    )
    for key in (
        "eirp_dbw",
        "fspl_db",
        "received_power_dbw",
        "received_power_dbm",
        "noise_power_dbm",
        "c_n0_db_hz",
        "eb_n0_db",
        "link_margin_db",
    ):
        assert round(getattr(metrics, key), 2) == static[key]
    expected_fspl = 20 * log10(4 * pi * 1e6 * 2.2e9 / 299_792_458)
    assert observed.slant_range_m == 1e6
    assert metrics.fspl_db == pytest.approx(expected_fspl)
    assert metrics.eirp_dbw == pytest.approx(10 + 26 - 1.5 - 0.4)
    assert metrics.total_system_losses_db == pytest.approx(expected_fspl + 3.5)
    assert metrics.received_power_dbw == pytest.approx(
        10 + 26 + 12 - expected_fspl - 3.5
    )
    assert metrics.received_power_dbm == pytest.approx(metrics.received_power_dbw + 30)
    assert metrics.noise_power_dbw == pytest.approx(
        10 * log10(1.380649e-23 * 290 * 1e6)
    )
    assert metrics.c_n_db == pytest.approx(
        metrics.received_power_dbw - metrics.noise_power_dbw
    )
    assert metrics.c_n0_db_hz == pytest.approx(metrics.c_n_db + 60)
    assert metrics.eb_n0_db == pytest.approx(metrics.c_n0_db_hz - 10 * log10(2e5))
    assert metrics.link_margin_db == pytest.approx(metrics.eb_n0_db - 7)


def test_range_frequency_and_direction_independence():
    grid = [sample(0, 500), sample(20, 1000), sample(40, 2000)]
    report = analyze_link_budget(grid, uplink=UPLINK, downlink=DOWNLINK)
    margins = [row.uplink.metrics.received_power_dbw for row in report.samples]
    assert margins[0] - margins[1] == pytest.approx(20 * log10(2))
    assert margins[1] - margins[2] == pytest.approx(20 * log10(2))
    for row in report.samples:
        assert (
            row.downlink.metrics.fspl_db - row.uplink.metrics.fspl_db
            == pytest.approx(20 * log10(2))
        )

    altered = analyze_link_budget(
        grid,
        uplink=UPLINK,
        downlink=replace(DOWNLINK, bandwidth_hz=10e6, system_temp_k=580),
    )
    for before, after in zip(report.samples, altered.samples):
        assert before.uplink == after.uplink
        assert (
            before.downlink.metrics.received_power_dbw
            == after.downlink.metrics.received_power_dbw
        )
        assert before.downlink.metrics.noise_power_dbw + 10 * log10(
            20
        ) == pytest.approx(after.downlink.metrics.noise_power_dbw)
    assert report.passes[0].uplink == altered.passes[0].uplink


def test_antenna_and_time_dependent_loss_models():
    def elapsed(observation, frequency_hz):
        assert frequency_hz == UPLINK.frequency_hz
        return (observation.timestamp_utc - START).total_seconds()

    dish = ParabolicDish(diameter_m=1.2, efficiency=0.65)
    modeled = replace(
        UPLINK,
        tx_antenna=AntennaConfig(
            dish, cable_loss_db=1.5, pointing=PointingModel(elapsed)
        ),
        additional_losses_db=lambda observation, frequency: 0.6
        + elapsed(observation, frequency),
        atmospheric_loss=lambda observation, frequency: frequency / 1e9
        + observation.elevation_deg / 20,
    )
    first, last = analyze_link_budget(
        [sample(0), sample(2)], uplink=modeled, downlink=DOWNLINK
    ).samples
    gain = calculate_parabolic_gain(1.2, UPLINK.frequency_hz, 0.65)
    beamwidth = calculate_half_power_beamwidth(1.2, UPLINK.frequency_hz)
    pointing = calculate_pointing_loss(2.0, beamwidth)
    assert last.uplink.tx_gain_dbi == pytest.approx(gain)
    assert last.uplink.losses.tx_modeled_pointing_db == pytest.approx(pointing)
    assert last.uplink.losses.tx_fixed_pointing_db == 0
    assert last.uplink.losses.rx_fixed_pointing_db == 0.3
    assert last.uplink.losses.rx_modeled_pointing_db == 0
    assert last.uplink.losses.additional_db == pytest.approx(2.6)
    assert last.uplink.losses.atmospheric_db == pytest.approx(3.2)
    assert (
        first.uplink.metrics.received_power_dbw - last.uplink.metrics.received_power_dbw
        == pytest.approx(2 + pointing)
    )
    assert first.downlink == last.downlink


def test_visibility_and_margin_are_independent_at_full_precision():
    base = analyze_link_budget([sample(0)], uplink=UPLINK, downlink=DOWNLINK)
    available = base.samples[0].uplink.metrics.eb_n0_db
    just_enough = replace(UPLINK, required_eb_n0_db=available)
    just_short = replace(UPLINK, required_eb_n0_db=available + 0.001)
    visible, masked, hidden = analyze_link_budget(
        [
            sample(0),
            sample(1, elevation=5, visible=False),
            sample(2, elevation=-5, visible=False),
        ],
        uplink=just_enough,
        downlink=just_short,
    ).samples
    assert visible.uplink.status == LinkStatus.AVAILABLE
    assert visible.uplink.metrics.link_margin_db == 0.0
    assert visible.downlink.status == LinkStatus.INSUFFICIENT_MARGIN
    assert visible.downlink.metrics.link_margin_db == pytest.approx(-0.001)
    for row, status in (
        (masked, LinkStatus.BELOW_ELEVATION_MASK),
        (hidden, LinkStatus.BELOW_HORIZON),
    ):
        assert row.is_visible is False
        assert row.uplink.status == row.downlink.status == status
        assert row.uplink.meets_margin is True
        assert row.downlink.meets_margin is False


def test_pass_statistics_interpolate_margin_and_split_at_propagation_errors():
    base = analyze_link_budget([sample(0)], uplink=UPLINK, downlink=DOWNLINK)
    required = base.samples[0].uplink.metrics.eb_n0_db - 2
    baseline = UPLINK.additional_losses_db

    def loss(observation, _frequency):
        assert observation.error_code == 0
        return {0: baseline, 10: baseline + 4, 30: baseline, 50: baseline}[
            (observation.timestamp_utc - START).total_seconds()
        ]

    up = replace(UPLINK, required_eb_n0_db=required, additional_losses_db=loss)
    down = replace(DOWNLINK, required_eb_n0_db=100)
    report = analyze_link_budget(
        [sample(0), sample(10), sample(30), sample(40, error=6), sample(50)],
        uplink=up,
        downlink=down,
    )
    first, second = report.passes
    assert (first.pass_id, second.pass_id) == (1, 2)
    assert first.start_utc == START
    assert first.end_utc == START + timedelta(seconds=30)
    assert first.sample_count == 3
    assert (
        first.slant_range_m.minimum
        == first.slant_range_m.average
        == first.slant_range_m.maximum
        == 1e6
    )
    margin = first.uplink.metrics["link_margin_db"]
    assert margin.minimum == pytest.approx(-2)
    assert margin.average == pytest.approx(2 / 3)
    assert margin.maximum == pytest.approx(2)
    assert first.uplink.worst_case_margin_db == margin.minimum
    assert first.uplink.available_duration_seconds == pytest.approx(15)
    assert first.downlink.available_duration_seconds == 0
    assert second.uplink.available_duration_seconds == 0
    invalid = report.samples[3]
    assert invalid.timestamp_utc == START + timedelta(seconds=40)
    assert invalid.error_code == 6
    assert invalid.error_message == "Satellite has decayed."
    assert invalid.is_visible is None
    assert invalid.uplink.status == invalid.downlink.status == LinkStatus.INVALID
    assert invalid.uplink.metrics is invalid.downlink.metrics is None
    assert invalid.uplink.meets_margin is None


def test_invalid_geometry_is_preserved_without_inventing_propagation_code():
    (invalid,) = analyze_link_budget(
        [sample(0, distance=float("nan"))], uplink=UPLINK, downlink=DOWNLINK
    ).samples
    assert invalid.error_code == 0
    assert invalid.error_message == "Invalid tracking geometry."
    assert invalid.uplink.status == LinkStatus.INVALID


def test_tracking_timestamps_are_normalized_and_must_increase():
    offset = timezone(timedelta(hours=5, minutes=30))
    shifted = replace(sample(0), timestamp_utc=START.astimezone(offset))
    report = analyze_link_budget([shifted], uplink=UPLINK, downlink=DOWNLINK)
    assert report.samples[0].timestamp_utc.tzinfo is UTC
    for invalid in ([sample(1), shifted], [sample(0), shifted]):
        with pytest.raises(ValueError, match="increase strictly"):
            analyze_link_budget(invalid, uplink=UPLINK, downlink=DOWNLINK)
    with pytest.raises(ValueError, match="timezone-aware"):
        analyze_link_budget(
            [replace(shifted, timestamp_utc=START.replace(tzinfo=None))],
            uplink=UPLINK,
            downlink=DOWNLINK,
        )
    assert analyze_link_budget([], uplink=UPLINK, downlink=DOWNLINK).passes == ()


def test_invalid_rf_configuration_and_loss_output():
    with pytest.raises(ValueError, match="frequency_hz"):
        replace(UPLINK, frequency_hz=0)
    with pytest.raises(ValueError, match="requires a beamwidth"):
        AntennaConfig(20, pointing=PointingModel(error_deg=1))
    bad_model = replace(UPLINK, atmospheric_loss=lambda _obs, _freq: -1)
    with pytest.raises(ValueError, match="Atmospheric loss"):
        analyze_link_budget([sample(0)], uplink=bad_model, downlink=DOWNLINK)


def test_real_sgp4_pass_feeds_tracking_range_and_visibility_into_both_links():
    tle = parse_tle(
        "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
        "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
    )
    station = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=10)
    duration = timedelta(minutes=25, seconds=5)
    step = timedelta(seconds=30)

    report = simulate_link_budget(
        tle, station, START, duration, step, uplink=UPLINK, downlink=DOWNLINK
    )
    geometry = track_satellite(tle, station, START, duration, step)

    for tracked, observed in zip(geometry, report.samples, strict=True):
        assert observed.timestamp_utc == tracked.timestamp_utc
        assert observed.slant_range_m == tracked.slant_range_km * 1000
        assert observed.is_visible == tracked.is_visible
        assert observed.uplink.metrics.received_power_dbw is not None
        assert observed.downlink.metrics.received_power_dbw is not None
    assert report.samples[-1].timestamp_utc == START + duration
    (contact,) = report.passes
    assert contact.sample_count > 1
    assert contact.uplink.available_duration_seconds > 0
    assert report.samples[-1].uplink.status == LinkStatus.BELOW_HORIZON
