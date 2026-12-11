# TLE orbital propagation

SatLink's `modules.orbit` package parses a single NORAD two-line element set and samples its orbit using SGP4. Supply the TLE closest to the period you want to simulate. Propagation and coordinate conversion run locally using Skyfield's bundled timescale data.

## Parse and propagate

```python
from datetime import timedelta

from modules.orbit import parse_tle, propagate_orbit

# Historical ISS elements from the Skyfield documentation.
tle = parse_tle(
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
samples = propagate_orbit(
    tle,
    start_utc=tle.epoch_utc,
    duration=timedelta(minutes=95),
    time_step=timedelta(minutes=1),
)

for sample in samples:
    if sample.error_code:
        print(sample.timestamp_utc, sample.error_message)
    else:
        print(sample.timestamp_utc, sample.latitude_deg, sample.longitude_deg)
```

`parse_tle(line1, line2)` accepts the two 69-column data lines, with optional line endings. Pass any satellite name separately. The parser checks the line numbers, fixed-width fields, checksums, matching catalogue IDs, epoch date, and orbital parameter ranges. It supports numeric and Alpha-5 catalogue IDs. Invalid input raises an exception with the failing field or line. See the [NORAD TLE format](https://celestrak.org/norad/documentation/tle-fmt.php) and [epoch convention](https://celestrak.org/columns/v04n03/).

| `TLE` field | Meaning |
| --- | --- |
| `catalogue_number` | Integer NORAD catalogue number |
| `epoch_utc` | Timezone-aware UTC datetime |
| `inclination_deg`, `raan_deg`, `argument_of_perigee_deg`, `mean_anomaly_deg` | TLE angles in degrees |
| `eccentricity` | Dimensionless eccentricity |
| `mean_motion_rev_per_day` | TLE mean motion in revolutions per day |
| `orbital_period_minutes` | Approximate period, 1440 divided by the TLE mean motion |
| `bstar` | TLE BSTAR drag term in inverse Earth radii |
| `line1`, `line2` | Validated TLE lines |

## Samples, frames, and errors

`propagate_orbit(tle, start_utc, duration, time_step)` accepts a timezone-aware datetime and two `timedelta`s. It converts the start to UTC. The returned list includes the start, regular samples, and the exact end. If the duration is shorter than one step, only the two endpoints are sampled. A zero duration produces one sample. The time step must be positive.

| `OrbitSample` field | Units or meaning |
| --- | --- |
| `timestamp_utc` | Timezone-aware UTC datetime |
| `position_teme_km` | Earth-centered TEME Cartesian position `(x, y, z)` in km |
| `velocity_teme_km_s` | Native TEME Cartesian velocity `(vx, vy, vz)` in km/s |
| `latitude_deg` | WGS84 geodetic latitude, north positive |
| `longitude_deg` | WGS84 longitude, east positive in the range −180° to +180° |
| `error_code` | 0 on success, positive for a library SGP4 error, or −1 if SGP4 produces non-finite vectors with a success code |
| `error_message` | Error details or `None` on success |

The exposed position and velocity come directly from python-sgp4 using WGS72 gravity constants. Skyfield transforms a separate copy from TEME through GCRS to Earth-fixed ITRS for the WGS84 geographic calculation. A failed sample retains its timestamp and status, with `None` in all four state and coordinate fields. See [python-sgp4](https://pypi.org/project/sgp4/) and [Skyfield's satellite coordinate guide](https://rhodesmill.org/skyfield/earth-satellites.html#satellite-latitude-longitude-and-height).

This backend is independent of Streamlit. It returns subsatellite points on the reference ellipsoid and leaves topocentric visibility and pass prediction to callers. The bundled timescale avoids an internet requirement and uses its available Earth orientation data. Python datetimes cannot represent a leap second as `23:59:60`.

## Verification

The tests use published SGP4 verification vectors for Vanguard 1 at epoch and six hours later, Skyfield's historical ISS latitude and longitude example, and a decaying Vallado verification case. See [Vallado et al.'s SGP4 reference and verification materials](https://celestrak.org/publications/AIAA/2006-6753/) and [Skyfield's ISS example](https://rhodesmill.org/skyfield/earth-satellites.html#loading-a-single-tle-set-from-strings).

```bash
python -m pytest -q tests/test_orbit_propagator.py
```
