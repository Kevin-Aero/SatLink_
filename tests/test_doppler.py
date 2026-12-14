from datetime import UTC, datetime, timedelta

import pytest

from modules.orbit import (
    GroundStation,
    TrackingSample,
    analyze_doppler,
    analyze_pass_doppler,
    doppler_shift_hz,
    parse_tle,
    predict_passes,
    track_satellite,
)

START = datetime(2014, 1, 23, 11, 17, tzinfo=UTC)
STEP = timedelta(seconds=60)
SITE = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=10)
ISS_LINES = (
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)


def sample(seconds, rate_m_s, *, error=0):
    return TrackingSample(
        timestamp_utc=START + timedelta(seconds=seconds),
        enu_km=None,
        azimuth_deg=None,
        elevation_deg=None,
        slant_range_km=None,
        is_visible=None,
        error_code=error,
        error_message="decayed" if error else None,
        range_rate_km_s=rate_m_s / 1000 if rate_m_s is not None else None,
    )


def test_reference_shift_sign_and_frequency_scaling():
    assert doppler_shift_hz(2.2e9, 0) == 0
    receding = doppler_shift_hz(2.2e9, 7000)
    assert receding == pytest.approx(-51_368.87, abs=0.01)
    assert doppler_shift_hz(2.2e9, -7000) == -receding
    assert doppler_shift_hz(4.4e9, 7000) == 2 * receding


@pytest.mark.parametrize("frequency", [0, -1, float("inf"), float("nan")])
def test_invalid_frequency(frequency):
    with pytest.raises(ValueError, match="carrier frequency"):
        doppler_shift_hz(frequency, 100)


@pytest.mark.parametrize("rate", [float("nan"), float("inf"), 299_792_458])
def test_invalid_radial_speed(rate):
    with pytest.raises(ValueError, match="Range rate"):
        doppler_shift_hz(1e9, rate)


@pytest.mark.parametrize(
    "kwargs", [{}, {"uplink_frequency_hz": 1e9, "tolerance_hz": -1}]
)
def test_invalid_carrier_configuration(kwargs):
    with pytest.raises(ValueError, match="frequency|tolerance"):
        analyze_doppler([], **kwargs)


def test_irregular_timestamps_both_carriers_and_tuning_correction():
    times = [0, 1, 3, 7]
    # A quadratic range-rate series whose derivative is 2t.
    samples = [sample(t, t**2 - 10) for t in times]
    report = analyze_doppler(
        samples,
        uplink_frequency_hz=2.2e9,
        downlink_frequency_hz=4.4e9,
        tolerance_hz=100,
    )

    for t, item in zip(times, report.samples):
        up, down = item.uplink, item.downlink
        assert item.timestamp_utc == START + timedelta(seconds=t)
        assert item.range_rate_m_s == t**2 - 10
        assert up.doppler_rate_hz_s == pytest.approx(doppler_shift_hz(2.2e9, 2 * t))
        assert down.shift_hz == pytest.approx(2 * up.shift_hz)
        assert up.received_frequency_hz == 2.2e9 + up.shift_hz
        assert up.tuning_correction_hz == up.shift_hz
        assert down.exceeds_tolerance == (abs(down.shift_hz) > 100)
    stats = report.uplink_statistics
    assert stats.max_positive_shift_hz == report.samples[0].uplink.shift_hz
    assert stats.max_negative_shift_hz == report.samples[-1].uplink.shift_hz
    assert stats.max_absolute_shift_hz == abs(report.samples[-1].uplink.shift_hz)
    assert stats.max_absolute_doppler_rate_hz_s == abs(
        report.samples[-1].uplink.doppler_rate_hz_s
    )
    assert (
        report.to_records()[0]["downlink_shift_hz"]
        == report.samples[0].downlink.shift_hz
    )


def test_differentiation_does_not_cross_propagation_errors():
    report = analyze_doppler(
        [sample(0, 5), sample(1, None, error=6), sample(2, 10), sample(4, 20)],
        downlink_frequency_hz=2.2e9,
    )
    first, failed, next_valid, last = report.samples
    assert first.downlink.doppler_rate_hz_s is None
    assert failed.error_code == 6
    assert failed.error_message == "decayed"
    assert failed.range_rate_m_s is failed.downlink is None
    assert next_valid.downlink.doppler_rate_hz_s == pytest.approx(
        doppler_shift_hz(2.2e9, 5)
    )
    assert last.downlink.doppler_rate_hz_s == next_valid.downlink.doppler_rate_hz_s
    assert report.downlink_statistics.max_positive_shift_hz is None
    assert report.uplink_statistics is None


def test_nonincreasing_timestamps_rejected():
    with pytest.raises(ValueError, match="increase strictly"):
        analyze_doppler([sample(2, -1), sample(2, 1)], uplink_frequency_hz=1e9)


def test_analytical_range_rate_matches_range_differences_and_skyfield_reference():
    tle = parse_tle(*ISS_LINES)
    minute_samples = track_satellite(tle, SITE, START, 5 * STEP, STEP)
    assert [s.range_rate_km_s for s in minute_samples] == pytest.approx(
        [-4.74, -3.24, -0.84, 1.90, 3.95, 5.14], abs=0.005
    )
    dt = timedelta(seconds=0.5)
    for minute in (0, 2, 4):
        center = START + minute * STEP
        before, at, after = track_satellite(tle, SITE, center - dt, 2 * dt, dt)
        finite_difference = (after.slant_range_km - before.slant_range_km) / (
            2 * dt.total_seconds()
        )
        assert at.range_rate_km_s == pytest.approx(finite_difference, abs=0.0001)


def test_analysis_keeps_each_contact_window_and_its_own_statistics():
    tle = parse_tle(*ISS_LINES)
    start = datetime(2014, 1, 23, 6, tzinfo=UTC)
    station = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=30)
    prediction = predict_passes(tle, station, start, timedelta(hours=7), STEP)
    contacts = analyze_pass_doppler(
        tle, station, prediction, STEP, downlink_frequency_hz=2.2e9
    )

    assert len(contacts) == 2
    for contact, window in zip(contacts, prediction.windows):
        assert contact.window == window
        assert contact.analysis.samples[0].timestamp_utc == window.start_utc
        assert contact.analysis.samples[-1].timestamp_utc == window.end_utc
        assert contact.analysis.downlink_statistics.max_positive_shift_hz > 0
        assert contact.analysis.downlink_statistics.max_negative_shift_hz < 0
        assert contact.analysis.downlink_statistics.max_absolute_doppler_rate_hz_s > 0
