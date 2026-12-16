# Dynamic ground station tracking

The Day 7 backend converts Day 6 SGP4 orbit samples into station-relative geometry and evaluates the station's elevation mask at every sample.

## Run a simulation

```python
from datetime import UTC, datetime, timedelta

from modules.orbit import GroundStation, parse_tle, track_satellite

tle = parse_tle(
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
station = GroundStation(
    name="Bluffton",
    latitude_deg=40.8939,
    longitude_deg=-83.8917,
    altitude_m=0.0,
    min_elevation_deg=15.0,
)
samples = track_satellite(
    tle,
    station,
    start_utc=datetime(2014, 1, 23, 11, 18, 7, tzinfo=UTC),
    duration=timedelta(minutes=10),
    time_step=timedelta(minutes=1),
)
for sample in samples:
    if sample.error_code:
        print(sample.timestamp_utc, sample.error_message)
    else:
        print(sample.timestamp_utc, sample.elevation_deg, sample.is_visible)
```

Use `track_orbit_samples(samples, station)` when Day 6 states are already available. This lets a caller track one propagated trajectory from multiple stations without running SGP4 again. `track_satellite` uses Day 6's sampling rules, including the initial timestamp and exact end. See [orbit propagation](orbit_propagation.md).

## Station inputs

| Field | Convention |
| --- | --- |
| `name` | Nonblank label |
| `latitude_deg` | WGS84 geodetic latitude from −90° to +90°, north positive |
| `longitude_deg` | Longitude from −180° to +180°, east positive |
| `altitude_m` | Signed metres above the WGS84 ellipsoid, finite and greater than the negative WGS84 polar radius. A below-ellipsoid site can have a negative height. |
| `min_elevation_deg` | Geometric elevation mask from 0° to 90°, inclusive |

## Reference frames and outputs

The satellite position starts in Earth-centred TEME. Skyfield rotates it into GCRS with the sample's UTC epoch. Skyfield also evaluates the WGS84 station's Earth-fixed position in GCRS at that same time. The engine subtracts those GCRS vectors and rotates the resulting line of sight into the station's local horizon frame. This accounts for Earth rotation and uses the ellipsoid normal as local up. See [Skyfield's satellite tracking guide](https://rhodesmill.org/skyfield/earth-satellites.html#satellite-altitude-azimuth-and-distance).

| `TrackingSample` field | Units or meaning |
| --- | --- |
| `timestamp_utc` | Day 6 sample timestamp in UTC |
| `enu_km` | Station-centred line-of-sight vector as `(east, north, up)` in kilometres |
| `azimuth_deg` | Bearing in degrees, clockwise from true north |
| `elevation_deg` | Geometric angle above the local horizon in degrees |
| `slant_range_km` | Straight-line station-to-satellite distance in kilometres |
| `range_rate_km_s` | Analytical slant range rate in km/s, positive for increasing distance. See [Doppler analysis](doppler_analysis.md). |
| `is_visible` | True when geometric elevation is greater than or equal to the station mask |
| `error_code`, `error_message` | Propagation status carried through from Day 6 |

Azimuth is geometrically undefined directly above or below the station. Visibility is sampled at the simulation timestamps and assumes a clear geometric horizon. Atmospheric refraction, terrain, and between-sample rise and set times are outside this model. A failed propagation sample keeps its UTC timestamp and error details. Its topocentric fields and visibility are `None`.

## Verification

The historical ISS and Bluffton example evaluates to about 350.256° azimuth, 16.276° elevation, and 1168.7 km slant range at 11:18:07 UTC. The regression tests also check signed ellipsoid height, ENU axes, elevation-mask equality, visibility changes over time, and SGP4 error propagation. See [Skyfield's published example](https://rhodesmill.org/skyfield/earth-satellites.html#satellite-altitude-azimuth-and-distance).

```bash
python -m pytest -q tests/test_satellite_tracking.py
```
