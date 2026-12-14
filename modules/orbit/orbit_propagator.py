"""Propagate a TLE with SGP4 and derive its WGS84 subsatellite coordinates."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache

import numpy as np
from sgp4.api import SGP4_ERRORS, WGS72, Satrec, jday
from skyfield.api import load, wgs84
from skyfield.positionlib import Geocentric
from skyfield.sgp4lib import TEME
from skyfield.units import Distance, Velocity

from modules.orbit.tle_parser import TLE


@dataclass(frozen=True, slots=True)
class OrbitSample:
    """UTC epoch, native TEME vectors, WGS84 coordinates, and SGP4 status."""

    timestamp_utc: datetime
    position_teme_km: tuple[float, float, float] | None
    velocity_teme_km_s: tuple[float, float, float] | None
    latitude_deg: float | None
    longitude_deg: float | None
    error_code: int
    error_message: str | None = None


@cache
def _timescale():
    return load.timescale(builtin=True)


def _geocentric_from_teme(timestamps, positions_km, velocities_km_s) -> Geocentric:
    """Convert batches of native SGP4 vectors to GCRS at their UTC epochs."""
    times = _timescale().from_datetimes(timestamps)
    return Geocentric.from_time_and_frame_vectors(
        times,
        TEME,
        Distance(km=np.asarray(positions_km).T),
        Velocity(km_per_s=np.asarray(velocities_km_s).T),
    )


def simulation_timestamps(
    start_utc: datetime, duration: timedelta, time_step: timedelta, *, max_samples: int | None = None
) -> tuple[datetime, ...]:
    """Build a UTC timeline with an exact endpoint and an optional allocation limit."""
    if start_utc.utcoffset() is None:
        raise ValueError("Simulation start must be a timezone-aware datetime.")
    if duration < timedelta(0):
        raise ValueError("Simulation duration must be non-negative.")
    if time_step <= timedelta(0):
        raise ValueError("Simulation time step must be positive.")

    try:
        start = start_utc.astimezone(UTC)
        end = start + duration
    except OverflowError as error:
        raise ValueError(
            "Simulation end is outside the supported datetime range."
        ) from error
    steps, remainder = divmod(duration, time_step)
    count = steps + 1 + bool(remainder)
    if max_samples is not None and (type(max_samples) is not int or max_samples < 1):
        raise ValueError("Maximum samples must be a positive integer.")
    if max_samples is not None and count > max_samples:
        raise ValueError(f"Simulation needs {count} samples, exceeding the limit of {max_samples}.")
    regular = tuple(start + i * time_step for i in range(steps + 1))
    return (*regular, end) if remainder else regular


def _julian_dates(timestamps: tuple[datetime, ...]) -> tuple[np.ndarray, np.ndarray]:
    dates = np.asarray([
        jday(t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6)
        for t in timestamps
    ])
    return np.ascontiguousarray(dates[:, 0]), np.ascontiguousarray(dates[:, 1])


def _propagate_timeline(
    tle: TLE, timestamps: tuple[datetime, ...], dates: tuple[np.ndarray, np.ndarray]
) -> list[OrbitSample]:
    satellite = Satrec.twoline2rv(tle.line1, tle.line2, WGS72)
    codes, positions, velocities = satellite.sgp4_array(*dates)

    # SGP4 vectors stay in their native frame. Only the geographic conversion
    # uses Skyfield's TEME → GCRS → ITRS rotation before applying WGS84.
    finite = np.isfinite(positions).all(axis=1) & np.isfinite(velocities).all(axis=1)
    valid = (codes == 0) & finite
    geographic = iter(())
    if valid.any():
        geocentric = _geocentric_from_teme(
            [timestamps[i] for i in np.flatnonzero(valid)],
            positions[valid],
            velocities[valid],
        )
        latitudes, longitudes = wgs84.latlon_of(geocentric)
        geographic = zip(latitudes.degrees, longitudes.degrees)

    samples = []
    for timestamp, code, position, velocity, usable in zip(
        timestamps, codes, positions, velocities, valid
    ):
        if not usable:
            error = int(code) if code else -1
            message = (
                SGP4_ERRORS.get(error, f"Unknown SGP4 error {error}.")
                if code
                else "SGP4 returned non-finite state vectors."
            )
            samples.append(
                OrbitSample(timestamp, None, None, None, None, error, message)
            )
            continue

        latitude, longitude = next(geographic)
        x, y, z = map(float, position)
        vx, vy, vz = map(float, velocity)
        samples.append(
            OrbitSample(
                timestamp, (x, y, z), (vx, vy, vz), float(latitude), float(longitude), 0
            )
        )
    return samples


def propagate_orbit(
    tle: TLE, start_utc: datetime, duration: timedelta, time_step: timedelta
) -> list[OrbitSample]:
    """Sample SGP4 at the start, on the regular grid, and at the exact end."""
    timestamps = simulation_timestamps(start_utc, duration, time_step)
    return _propagate_timeline(tle, timestamps, _julian_dates(timestamps))
