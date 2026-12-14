from dataclasses import replace
from datetime import UTC, timedelta, timezone

import pytest
from test_dynamic_link_budget import DOWNLINK, UPLINK
from test_mission_performance import MODEM, START, _iss_tle

from modules.calculations.link_budget import SPEED_OF_LIGHT
from modules.mission.communication_windows import CommunicationRequirements
from modules.mission.ground_station_network import (
    GroundStationNetwork,
    NetworkStation,
    StationLink,
)
from modules.orbit import GroundStation, propagate_orbit

DURATION = timedelta(minutes=25, seconds=5)
STEP = timedelta(seconds=30)
LINK = StationLink(UPLINK, replace(DOWNLINK, tx_power_watts=1000), MODEM)


def station(name, lat=40.8939, lon=-83.8917, *, mask=10, link=LINK):
    return NetworkStation(
        GroundStation(name, lat, lon, altitude_m=300, min_elevation_deg=mask), link
    )


def test_multi_station_overlapping_passes_and_no_visibility():
    network = GroundStationNetwork(
        (
            station("Bluffton"),
            station("Nearby", lon=-83, mask=15),
            station("No view", lat=-90, mask=90),
        )
    )
    result = network.simulate(_iss_tle(), START, DURATION, STEP)
    first, nearby, absent = result.stations.values()
    assert result.timestamps_utc[-1] == START + DURATION
    assert all(
        len(row.tracking) == len(result.timestamps_utc)
        for row in result.stations.values()
    )
    a, b = first.geometric_passes[0], nearby.geometric_passes[0]
    assert max(a.start_utc, b.start_utc) < min(a.end_utc, b.end_utc)
    assert absent.geometric_passes == absent.performance.availability.windows == ()
    assert absent.performance.transferred.bits == 0
    assert first.performance.transferred.bits == pytest.approx(
        400 * first.performance.usable_duration_seconds
    )
    index = next(i for i, row in enumerate(first.tracking) if row.is_visible)
    tracking = first.tracking[index]
    doppler = first.doppler.samples[index]
    assert first.link_budget.samples[index].slant_range_m == pytest.approx(
        tracking.slant_range_km * 1000
    )
    assert doppler.downlink.shift_hz == pytest.approx(
        -DOWNLINK.frequency_hz * tracking.range_rate_km_s * 1000 / SPEED_OF_LIGHT
    )


def test_rf_mask_keeps_the_original_geometric_pass():
    strict_link = replace(
        LINK,
        requirements=CommunicationRequirements(
            minimum_elevation_deg=80,
            direction="downlink",
        ),
    )
    report = (
        GroundStationNetwork((station("Local", link=strict_link),))
        .analyze(propagate_orbit(_iss_tle(), START, DURATION, STEP))
        .stations["Local"]
    )
    assert report.geometric_passes
    assert (
        report.performance.usable_duration_seconds
        < report.geometric_passes[0].duration_seconds
    )


def test_network_validates_unique_identifiers():
    with pytest.raises(ValueError, match="uniquely named"):
        GroundStationNetwork((station("Duplicate"), station("Duplicate", lon=0)))


def test_orbit_with_offset_timestamps_is_normalized_for_consumers():
    orbit = propagate_orbit(_iss_tle(), START, timedelta(seconds=5), STEP)
    offset = timezone(timedelta(hours=5, minutes=30))
    shifted = [
        replace(sample, timestamp_utc=sample.timestamp_utc.astimezone(offset))
        for sample in orbit
    ]
    result = GroundStationNetwork((station("Local"),)).analyze(shifted)
    assert result.timestamps_utc == tuple(row.timestamp_utc for row in orbit)
    assert all(
        row.timestamp_utc.tzinfo is UTC for row in result.stations["Local"].tracking
    )
