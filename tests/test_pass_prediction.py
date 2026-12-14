from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from modules.orbit import GroundStation, TrackingSample, parse_tle, track_satellite
from modules.orbit.pass_prediction import PassPredictionError, predict_passes

ISS_LINES = (
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
SITE = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=30)
COARSE = timedelta(minutes=5)


def utc(hour, minute=0, second=0):
    return datetime(2014, 1, 23, hour, minute, second, tzinfo=UTC)


def prediction(start, duration, *, step=COARSE, station=SITE):
    return predict_passes(parse_tle(*ISS_LINES), station, start, duration, step)


def test_single_pass_matches_published_reference_and_threshold():
    result = prediction(utc(6, 24), timedelta(minutes=6))
    (window,) = result.windows
    for actual, expected in (
        (window.aos_utc, utc(6, 25, 37)),
        (window.max_elevation_utc, utc(6, 26, 58)),
        (window.los_utc, utc(6, 28, 19)),
    ):
        assert abs((actual - expected).total_seconds()) < 1
    assert window.max_elevation_deg == pytest.approx(54.357, abs=0.002)
    assert window.min_slant_range_km == pytest.approx(506.408, abs=0.01)
    assert window.duration_seconds == pytest.approx(162.5, abs=0.15)
    assert window.is_complete
    for when, azimuth in (
        (window.aos_utc, window.aos_azimuth_deg),
        (window.los_utc, window.los_azimuth_deg),
    ):
        (track,) = track_satellite(
            parse_tle(*ISS_LINES), SITE, when, timedelta(0), COARSE
        )
        assert track.elevation_deg == pytest.approx(30, abs=0.03)
        assert track.azimuth_deg == pytest.approx(azimuth)


def test_two_passes_and_contact_statistics():
    duration = timedelta(hours=7)
    result = prediction(utc(6), duration)
    first, second = result.windows
    assert first.end_utc < second.start_utc
    assert abs((second.aos_utc - utc(12, 54, 56)).total_seconds()) < 1
    stats = result.statistics
    assert (stats.window_count, stats.complete_count, stats.partial_count) == (2, 2, 0)
    assert stats.total_contact_seconds == pytest.approx(
        first.duration_seconds + second.duration_seconds
    )
    assert stats.total_contact_seconds <= duration.total_seconds()
    assert stats.average_duration_seconds == pytest.approx(
        stats.total_contact_seconds / 2
    )
    assert stats.longest_pass_id == second.pass_id
    assert stats.shortest_pass_id == first.pass_id
    assert stats.longest_duration_seconds == second.duration_seconds
    assert stats.shortest_duration_seconds == first.duration_seconds
    assert stats.max_observed_elevation_deg == second.max_elevation_deg
    assert stats.visibility_percent == pytest.approx(
        100 * stats.total_contact_seconds / duration.total_seconds()
    )
    assert result.to_records()[1]["tca_utc"] == second.tca_utc


@pytest.mark.parametrize(
    ("start", "minutes", "has_aos", "has_los"),
    [
        (utc(6, 26), 4, False, True),
        (utc(6, 23), 4, True, False),
        (utc(6, 26), 1, False, False),
    ],
)
def test_partial_and_continuous_windows(start, minutes, has_aos, has_los):
    duration = timedelta(minutes=minutes)
    result = prediction(start, duration)
    (window,) = result.windows
    assert not window.is_complete
    assert (window.aos_utc is not None) == has_aos
    assert (window.los_utc is not None) == has_los
    assert window.start_utc == (window.aos_utc or start)
    assert window.end_utc == (window.los_utc or start + duration)
    assert result.statistics.partial_count == 1
    if not has_aos and not has_los:
        assert result.statistics.visibility_percent == 100
        assert window.duration_seconds == duration.total_seconds()


def test_no_pass_statistics():
    result = prediction(utc(6, 30), timedelta(minutes=5))
    assert result.windows == ()
    assert (
        result.statistics.total_contact_seconds
        == result.statistics.visibility_percent
        == 0
    )
    assert result.statistics.average_duration_seconds is None
    assert result.statistics.max_observed_elevation_deg < SITE.min_elevation_deg


def test_sampling_resolution_and_grazing_pass():
    site = replace(SITE, min_elevation_deg=54.35)
    start, duration = utc(6, 24), timedelta(minutes=5)
    (fine,) = prediction(
        start, duration, step=timedelta(seconds=1), station=site
    ).windows
    (coarse,) = prediction(start, duration, station=site).windows
    assert 0 < coarse.duration_seconds < 5
    for key in ("aos_utc", "los_utc", "max_elevation_utc", "tca_utc"):
        assert abs((getattr(coarse, key) - getattr(fine, key)).total_seconds()) < 0.5


def test_maximum_elevation_and_minimum_range_can_peak_at_different_times(monkeypatch):
    start = utc(11)

    def tracking(tle, station, instant, duration, step):
        times = [instant + i * step for i in range(duration // step + 1)]
        if times[-1] < instant + duration:
            times.append(instant + duration)
        samples = []
        for time in times:
            seconds = (time - start).total_seconds()
            elevation = 60 - (seconds - 50) ** 2 / 100
            distance = 500 + (seconds - 60) ** 2 / 100
            samples.append(
                TrackingSample(
                    time,
                    None,
                    10,
                    elevation,
                    distance,
                    elevation >= station.min_elevation_deg,
                    0,
                )
            )
        return samples

    monkeypatch.setattr("modules.orbit.pass_prediction.track_satellite", tracking)
    (window,) = prediction(start, timedelta(seconds=120)).windows
    assert (window.max_elevation_utc - start).total_seconds() == pytest.approx(
        50, abs=0.125
    )
    assert (window.tca_utc - start).total_seconds() == pytest.approx(60, abs=0.125)
    assert window.max_elevation_deg == pytest.approx(60, abs=0.001)
    assert window.min_slant_range_km == pytest.approx(500, abs=0.001)


@pytest.mark.parametrize(
    ("start", "duration", "step", "message"),
    [
        (utc(6), timedelta(0), COARSE, "duration"),
        (utc(6), timedelta(-1), COARSE, "duration"),
        (utc(6), timedelta(1), timedelta(0), "time step"),
        (utc(6).replace(tzinfo=None), timedelta(1), COARSE, "timezone-aware"),
    ],
)
def test_invalid_prediction_inputs(start, duration, step, message):
    with pytest.raises(ValueError, match=message):
        prediction(start, duration, step=step)


def test_invalid_tle_and_mask_rejected_at_construction():
    with pytest.raises(ValueError, match="checksum"):
        parse_tle(ISS_LINES[0][:-1] + "0", ISS_LINES[1])
    with pytest.raises(ValueError, match="Minimum elevation"):
        replace(SITE, min_elevation_deg=-1)


def test_failed_propagation_invalidates_the_prediction():
    tle = parse_tle(
        "1 28872U 05037B   05333.02012661  .25992681  00000-0  24476-3 0  1534",
        "2 28872  96.4736 157.9986 0303955 244.0492 110.6523 16.46015938 10708",
    )
    with pytest.raises(PassPredictionError, match="decayed") as error:
        predict_passes(tle, SITE, tle.epoch_utc, timedelta(hours=1), COARSE)
    assert error.value.error_code == 6
    assert error.value.timestamp_utc > tle.epoch_utc
