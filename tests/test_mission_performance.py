from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from modules.calculations.dynamic_link_budget import (
    DirectionSample,
    DynamicLinkBudget,
    LinkBudgetSample,
    LinkMetrics,
    LinkStatus,
)
from modules.communications.throughput import ThroughputConfig
from modules.mission.communication_windows import CommunicationRequirements, LimitingFactor
from modules.mission.mission_performance import analyze_mission_performance, simulate_mission_performance
from modules.orbit import GroundStation, parse_tle
from test_communication_windows import doppler
from test_dynamic_link_budget import DOWNLINK, UPLINK


START = datetime(2014, 1, 23, 11, 12, tzinfo=UTC)
MODEM = ThroughputConfig("BPSK", 1000, roll_off=0, coding_rate=0.5, protocol_overhead_fraction=0.2)


def _iss_tle():
    return parse_tle(
        "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
        "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
    )


def budget_sample(seconds, *, elevation=20, carrier_to_density=40, threshold=4, uplink=None):
    signal = LinkMetrics(*([0.0] * 8), carrier_to_density, 10, 10 - threshold)
    downlink = DirectionSample(LinkStatus.AVAILABLE, signal, required_eb_n0_db=threshold)
    return LinkBudgetSample(
        START + timedelta(seconds=seconds), elevation, 1e6, elevation >= 0,
        uplink or downlink, downlink,
    )


def budget(*samples):
    return DynamicLinkBudget(samples, ())


def test_variable_rates_and_partial_windows_across_passes():
    grid = budget(*(
        budget_sample(t, elevation=el)
        for t, el in [(0, -5), (10, 5), (30, -5), (70, 5), (90, 5), (100, -5)]
    ))

    def rate_limit(sample):
        return 100 + 2 * (sample.timestamp_utc - START).total_seconds()

    result = analyze_mission_performance(
        grid, MODEM, gross_rate_limit_bps=rate_limit, mission_target_bits=4000,
    )
    assert [contact.pass_id for contact in result.passes] == [1, 2]
    assert [contact.usable_duration_seconds for contact in result.passes] == [15, 45]
    assert [contact.transferred.bits for contact in result.passes] == pytest.approx([750, 4410])
    assert result.usable_duration_seconds == 60
    assert result.transferred.bits == pytest.approx(5160)
    assert result.transferred.bytes == pytest.approx(645)
    assert result.transferred.megabytes == pytest.approx(0.000645)
    assert result.transferred.gigabytes == pytest.approx(0.000000645)
    assert result.average_contact_payload_bps == pytest.approx(86)
    assert result.average_mission_payload_bps == pytest.approx(51.6)
    assert result.maximum_configured_payload_bps == pytest.approx(120)
    assert result.peak_usable_payload_bps == pytest.approx(116)
    assert result.mission_target_completion_percent == pytest.approx(129)
    assert result.samples[0].usable_payload_bps == 0
    assert result.samples[1].usable_payload_bps == pytest.approx(48)


def test_ber_floor_does_not_get_relaxed_by_margin_and_uses_gross_rate():
    # At 100 bit/s the endpoint Eb/N0 is 0 dB. At 10 bit/s it is 10 dB.
    # Both endpoints meet the manual margin allowance; only the second meets BER.
    grid = budget(
        budget_sample(0, carrier_to_density=20, threshold=2),
        budget_sample(10, carrier_to_density=20, threshold=2),
    )
    result = analyze_mission_performance(
        grid, MODEM, target_ber=1e-5,
        requirements=CommunicationRequirements(direction="downlink", required_margin_db=-5),
        gross_rate_limit_bps=lambda row: 100 if row.timestamp_utc == START else 10,
    )
    first, last = result.samples
    assert first.eb_n0_db == 0
    assert first.theoretical_ber > 1e-5
    assert first.usable_payload_bps == 0
    assert last.eb_n0_db == 10
    assert last.theoretical_ber < 1e-5
    assert last.usable_payload_bps == 4
    assert result.usable_duration_seconds == pytest.approx(0.412142, abs=1e-6)
    assert LimitingFactor.INSUFFICIENT_DOWNLINK_EB_N0 in result.availability.samples[0].limiting_factors


def test_margin_doppler_failures_and_missing_data_gate_throughput():
    grid = budget(*(budget_sample(t) for t in (0, 20, 70)))
    requirements = CommunicationRequirements(direction="downlink", doppler_tolerance_hz=50)
    shifts = [doppler(0, downlink=100), doppler(20, downlink=0), doppler(70, downlink=0)]
    result = analyze_mission_performance(
        grid, MODEM, requirements=requirements, doppler_samples=shifts,
        gross_rate_limit_bps=200,
    )
    assert result.usable_duration_seconds == 60
    assert result.transferred.bits == 4800
    assert result.availability.windows[0].partial_end
    assert LimitingFactor.EXCESSIVE_DOWNLINK_DOPPLER in result.availability.samples[0].limiting_factors

    missing = analyze_mission_performance(grid, MODEM, requirements=requirements)
    assert missing.transferred.bits == missing.peak_usable_payload_bps == 0
    assert missing.passes[0].transferred.bits == 0

    low_margin = analyze_mission_performance(
        grid, MODEM, requirements=CommunicationRequirements(direction="downlink", required_margin_db=12),
    )
    assert low_margin.transferred.bits == 0
    factors = low_margin.availability.samples[0].limiting_factors
    assert LimitingFactor.INSUFFICIENT_DOWNLINK_MARGIN in factors


def test_bidirectional_gate_and_unavailable_geometry():
    failed_uplink = DirectionSample(LinkStatus.INVALID)
    grid = budget(
        budget_sample(0, uplink=failed_uplink), budget_sample(20, uplink=failed_uplink),
        replace(budget_sample(40), is_visible=False),
    )
    required = CommunicationRequirements(direction="bidirectional")
    result = analyze_mission_performance(grid, MODEM, requirements=required)
    assert result.transferred.bits == 0
    assert [row.usable_payload_bps for row in result.samples] == [0, 0, 0]
    assert LimitingFactor.INVALID_UPLINK_BUDGET in result.availability.samples[0].limiting_factors
    assert LimitingFactor.INVALID_PROPAGATION in result.availability.samples[-1].limiting_factors


def test_empty_and_singleton_missions_have_no_elapsed_transfer():
    empty = analyze_mission_performance(budget(), MODEM, mission_target_bits=1)
    assert empty.samples == empty.passes == ()
    assert empty.mission_target_completion_percent == 0
    instant = analyze_mission_performance(budget(budget_sample(0)), MODEM)
    assert instant.samples[0].usable_payload_bps > 0
    assert instant.transferred.bits == instant.average_mission_payload_bps == 0


@pytest.mark.parametrize("target", [0, -1, float("inf")])
def test_invalid_mission_target(target):
    with pytest.raises(ValueError, match="Mission data target"):
        analyze_mission_performance(budget(), MODEM, mission_target_bits=target)


def test_simulation_respects_exact_end_station_mask_and_configured_line_rate():
    tle = _iss_tle()
    station = GroundStation("Station", 0, 0, min_elevation_deg=90)
    result = simulate_mission_performance(
        tle, station, START, timedelta(seconds=10), timedelta(seconds=6),
        uplink=UPLINK, downlink=DOWNLINK,
        throughput=ThroughputConfig("BPSK", 2e6, roll_off=0),
    )
    assert result.samples[-1].timestamp_utc == START + timedelta(seconds=10)
    assert result.availability.statistics.simulation_duration_seconds == 10
    assert result.maximum_configured_payload_bps == DOWNLINK.bit_rate_bps
    assert result.transferred.bits == 0


def test_contact_can_start_and_end_between_two_infeasible_samples():
    grid = budget(budget_sample(0, elevation=-10), budget_sample(30, elevation=20))
    shifts = [doppler(0, downlink=0), doppler(30, downlink=150)]
    result = analyze_mission_performance(
        grid, MODEM,
        requirements=CommunicationRequirements(direction="downlink", doppler_tolerance_hz=100),
        doppler_samples=shifts, gross_rate_limit_bps=200,
    )
    assert [row.usable_payload_bps for row in result.samples] == [0, 0]
    assert result.usable_duration_seconds == 10
    assert result.transferred.bits == 800
    assert result.peak_usable_payload_bps == 80


def test_invalid_rf_observation_prevents_interpolation_across_the_gap():
    first = budget_sample(0)
    invalid = replace(budget_sample(10), downlink=DirectionSample(LinkStatus.INVALID))
    third = budget_sample(20)
    last = budget_sample(25)
    result = analyze_mission_performance(
        budget(first, invalid, third, last), MODEM, gross_rate_limit_bps=200,
    )
    assert result.usable_duration_seconds == 5
    assert result.transferred.bits == 400
    assert result.samples[1].eb_n0_db is None


def test_tle_contact_transfers_payload_with_receiver_bandwidth_limit():
    station = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=10)
    downlink = replace(
        DOWNLINK, tx_power_watts=1000, modulation="BPSK", target_ber=1e-5,
        required_eb_n0_db=None, bandwidth_hz=500_000,
    )
    report = simulate_mission_performance(
        _iss_tle(), station, START, timedelta(minutes=25, seconds=5), timedelta(seconds=30),
        uplink=UPLINK, downlink=downlink,
        throughput=ThroughputConfig("BPSK", 2e6, roll_off=0.25, coding_rate=0.5),
    )
    assert report.usable_duration_seconds > 0
    assert report.maximum_configured_payload_bps == 200_000
    assert report.transferred.bits == pytest.approx(200_000 * report.usable_duration_seconds)
