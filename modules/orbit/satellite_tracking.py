"""Time-dependent topocentric geometry derived from native SGP4 states."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from modules.orbit.ground_station import GroundStation
from modules.orbit.orbit_propagator import (
    OrbitSample,
    _geocentric_from_teme,
    propagate_orbit,
)
from modules.orbit.tle_parser import TLE


@dataclass(frozen=True, slots=True)
class TrackingSample:
    """Station-relative geometry and visibility at a single UTC epoch."""

    timestamp_utc: datetime
    enu_km: tuple[float, float, float] | None
    azimuth_deg: float | None
    elevation_deg: float | None
    slant_range_km: float | None
    is_visible: bool | None
    error_code: int
    error_message: str | None = None
    range_rate_km_s: float | None = None


def track_orbit_samples(
    samples: Iterable[OrbitSample], station: GroundStation
) -> list[TrackingSample]:
    """Track already propagated samples, preserving input order and errors."""
    ordered_samples = list(samples)
    usable = [sample for sample in ordered_samples if sample.error_code == 0]
    measurements = iter(())
    if usable:
        satellite = _geocentric_from_teme(
            [sample.timestamp_utc for sample in usable],
            [sample.position_teme_km for sample in usable],
            [sample.velocity_teme_km_s for sample in usable],
        )
        location = station.to_skyfield()
        # Both vectors are GCRS at these same times. Skyfield applies the
        # time-dependent Earth rotation when computing the observer and its horizon.
        relative = satellite - location.at(satellite.t)
        north, east, up = relative.frame_xyz(location).km
        horizontal = np.hypot(east, north)
        azimuth = np.degrees(np.arctan2(east, north)) % 360.0
        elevation = np.degrees(np.arctan2(up, horizontal))
        slant_range = np.hypot(horizontal, up)
        # The GCRS relative velocity includes the rotating observer's velocity.
        projection = np.sum(relative.xyz.km * relative.velocity.km_per_s, axis=0)
        radial_rate = np.divide(
            projection,
            slant_range,
            out=np.full_like(slant_range, np.nan),
            where=slant_range > 0,
        )
        measurements = zip(
            east, north, up, azimuth, elevation, slant_range, radial_rate
        )

    result = []
    for sample in ordered_samples:
        if sample.error_code:
            result.append(
                TrackingSample(
                    sample.timestamp_utc,
                    None,
                    None,
                    None,
                    None,
                    None,
                    sample.error_code,
                    sample.error_message,
                )
            )
            continue
        east, north, up, azimuth, elevation, slant_range, radial_rate = map(
            float, next(measurements)
        )
        result.append(
            TrackingSample(
                timestamp_utc=sample.timestamp_utc,
                enu_km=(east, north, up),
                azimuth_deg=azimuth,
                elevation_deg=elevation,
                slant_range_km=slant_range,
                is_visible=elevation >= station.min_elevation_deg,
                error_code=0,
                range_rate_km_s=radial_rate if np.isfinite(radial_rate) else None,
            )
        )
    return result


def track_satellite(
    tle: TLE,
    station: GroundStation,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
) -> list[TrackingSample]:
    """Propagate a TLE with Day 6 and track it from a WGS84 ground station."""
    return track_orbit_samples(
        propagate_orbit(tle, start_utc, duration, time_step), station
    )
