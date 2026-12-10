from datetime import UTC, datetime, timedelta, timezone

import pytest
from sgp4.io import compute_checksum

from modules.orbit import parse_tle, propagate_orbit

# Vanguard 1 from Vallado's SGP4 verification data.
VANGUARD_1 = "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753"
VANGUARD_2 = "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"

# Historical ISS example from the Skyfield documentation.
ISS_1 = "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082"
ISS_2 = "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473"


def replace_field(line, start, value):
    body = line[:start] + value + line[start + len(value) : 68]
    return f"{body}{compute_checksum(body)}"


def test_parse_tle_elements():
    tle = parse_tle(VANGUARD_1 + "\r\n", VANGUARD_2)

    assert tle.catalogue_number == 5
    assert tle.epoch_utc == datetime(2000, 6, 27, 18, 50, 19, 733568, UTC)
    assert tle.inclination_deg == 34.2682
    assert tle.raan_deg == 348.7242
    assert tle.eccentricity == 0.1859667
    assert tle.argument_of_perigee_deg == 331.7664
    assert tle.mean_anomaly_deg == 19.3264
    assert tle.mean_motion_rev_per_day == 10.82419157
    assert tle.orbital_period_minutes == pytest.approx(133.03533947)
    assert tle.bstar == pytest.approx(2.8098e-5)


def test_alpha5_catalogue_and_signed_bstar():
    line1 = replace_field(replace_field(VANGUARD_1, 2, "E8493"), 53, "-28098-4")
    line2 = replace_field(VANGUARD_2, 2, "E8493")
    tle = parse_tle(line1, line2)

    assert tle.catalogue_number == 148493
    assert tle.bstar == pytest.approx(-2.8098e-5)


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("56366.50000000", datetime(2056, 12, 31, 12, tzinfo=UTC)),
        ("57001.00000000", datetime(1957, 1, 1, tzinfo=UTC)),
        ("98000.00000000", datetime(1997, 12, 31, tzinfo=UTC)),
    ],
)
def test_epoch_rollover_and_leap_year(field, expected):
    line1 = replace_field(VANGUARD_1, 18, field)
    assert parse_tle(line1, VANGUARD_2).epoch_utc == expected


@pytest.mark.parametrize(
    ("line1", "line2", "error"),
    [
        (VANGUARD_1[:-1], VANGUARD_2, "69 ASCII columns"),
        (VANGUARD_2, VANGUARD_1, "line 1"),
        (VANGUARD_1[:-1] + "0", VANGUARD_2, "checksum"),
        (VANGUARD_1, VANGUARD_2[:-1] + "X", "checksum"),
        (replace_field(VANGUARD_1, 2, "I1234"), VANGUARD_2, "invalid catalogue"),
        (VANGUARD_1, replace_field(VANGUARD_2, 2, "00006"), "must match"),
        (replace_field(VANGUARD_1, 20, "367"), VANGUARD_2, "epoch day"),
        (replace_field(VANGUARD_1, 18, "01366"), VANGUARD_2, "epoch day"),
        (VANGUARD_1, replace_field(VANGUARD_2, 8, "180.0001"), "Inclination"),
        (VANGUARD_1, replace_field(VANGUARD_2, 17, "361.0000"), "RAAN"),
        (VANGUARD_1, replace_field(VANGUARD_2, 26, "-000001"), "line 2"),
        (VANGUARD_1, replace_field(VANGUARD_2, 52, " 0.00000000"), "mean motion"),
    ],
)
def test_invalid_tle(line1, line2, error):
    with pytest.raises(ValueError, match=error):
        parse_tle(line1, line2)


def test_teme_vectors_against_vallado_reference():
    tle = parse_tle(VANGUARD_1, VANGUARD_2)
    samples = propagate_orbit(
        tle, tle.epoch_utc, timedelta(hours=6), timedelta(hours=6)
    )
    initial, later = samples

    assert initial.error_code == later.error_code == 0
    assert initial.error_message is None
    assert initial.position_teme_km == pytest.approx(
        (7022.46529266, -1400.08296755, 0.03995155), abs=1e-6
    )
    assert initial.velocity_teme_km_s == pytest.approx(
        (1.893841015, 6.405893759, 4.534807250), abs=1e-8
    )
    assert later.position_teme_km == pytest.approx(
        (-7154.03120202, -3783.17682504, -3536.19412294), abs=1e-6
    )
    assert later.velocity_teme_km_s == pytest.approx(
        (4.741887409, -4.151817765, -2.093935425), abs=1e-8
    )


def test_geographic_coordinates_against_iss_reference():
    tle = parse_tle(ISS_1, ISS_2)
    start = datetime(2014, 1, 23, 11, 18, 7, tzinfo=UTC)
    (sample,) = propagate_orbit(tle, start, timedelta(0), timedelta(minutes=1))

    assert sample.timestamp_utc == start
    assert sample.error_code == 0
    # Expected coordinates rounded to 0.1 arcsecond in the published example.
    assert sample.latitude_deg == pytest.approx(50 + 14 / 60 + 37.4 / 3600, abs=0.0001)
    assert sample.longitude_deg == pytest.approx(
        -(86 + 23 / 60 + 23.3 / 3600), abs=0.0001
    )


def test_fractional_time_step_includes_exact_end_and_normalizes_utc():
    tle = parse_tle(ISS_1, ISS_2)
    offset = timezone(timedelta(hours=5, minutes=30))
    start = tle.epoch_utc.astimezone(offset)

    samples = propagate_orbit(
        tle, start, timedelta(seconds=1), timedelta(milliseconds=400)
    )

    assert [s.timestamp_utc for s in samples] == [
        tle.epoch_utc + timedelta(milliseconds=m) for m in (0, 400, 800, 1000)
    ]
    assert all(s.timestamp_utc.tzinfo is UTC and s.error_code == 0 for s in samples)
    assert len({s.longitude_deg for s in samples}) == len(samples)


def test_decay_retains_error_status_and_successful_samples():
    # Vallado's decaying satellite 28872.
    tle = parse_tle(
        "1 28872U 05037B   05333.02012661  .25992681  00000-0  24476-3 0  1534",
        "2 28872  96.4736 157.9986 0303955 244.0492 110.6523 16.46015938 10708",
    )
    step = timedelta(hours=1)
    usable, failed = propagate_orbit(tle, tle.epoch_utc, step, step)

    assert usable.error_code == 0
    assert failed.timestamp_utc == tle.epoch_utc + step
    assert failed.error_code == 6
    assert "decayed" in failed.error_message
    assert failed.position_teme_km is None
    assert failed.velocity_teme_km_s is None
    assert failed.latitude_deg is None
    assert failed.longitude_deg is None


@pytest.mark.parametrize(
    ("start", "duration", "step", "error"),
    [
        (datetime(2014, 1, 23), timedelta(0), timedelta(1), "timezone-aware"),
        (datetime(2014, 1, 23, tzinfo=UTC), timedelta(-1), timedelta(1), "duration"),
        (datetime(2014, 1, 23, tzinfo=UTC), timedelta(1), timedelta(0), "time step"),
        (
            datetime.max.replace(tzinfo=UTC),
            timedelta(1),
            timedelta(1),
            "datetime range",
        ),
    ],
)
def test_invalid_simulation_inputs(start, duration, step, error):
    with pytest.raises(ValueError, match=error):
        propagate_orbit(parse_tle(ISS_1, ISS_2), start, duration, step)
