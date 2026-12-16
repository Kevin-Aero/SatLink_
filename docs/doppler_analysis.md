# Doppler and range-rate analysis

Day 9 adds analytical slant range rate to Day 7 tracking and predicts first-order
Doppler shift for independent uplink and downlink carriers.

## Equations and conventions

At each tracking timestamp the satellite and WGS84 observer positions and
velocities are represented in GCRS using the shared Day 7 frame conversion.
The station velocity includes Earth rotation. With **r** the observer-to-satellite
vector and **v** the satellite velocity minus the observer velocity,

```text
range rate = dot(r, v) / norm(r)
Doppler shift (Hz) = −(range rate in m/s / 299792458) × nominal frequency (Hz)
received frequency = nominal frequency + Doppler shift
```

Day 7 exposes `range_rate_km_s`. Doppler results expose `range_rate_m_s`.
Positive range rate means increasing separation and produces a negative shift.
Negative range rate produces a positive shift. In the 2.2 GHz reference case,
7000 m/s of recession produces approximately −51.369 kHz.

Each carrier is modeled independently using the same instantaneous radial rate.
The first-order, non-relativistic approximation applies when radial speeds are
small relative to the speed of light. The calculation excludes transponder
turnaround ratios, propagation delay, clock effects and relativistic corrections.
The receiver tuning correction is the signed offset to add to its nominal tuning
frequency. An optional tolerance flags samples where the absolute offset exceeds
the tolerance. Equality falls within tolerance.

## Run the analysis

```python
from datetime import UTC, datetime, timedelta

from modules.orbit import (
    GroundStation, analyze_doppler, analyze_pass_doppler,
    parse_tle, predict_passes, track_satellite,
)

tle = parse_tle(
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
station = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=30)
start = datetime(2014, 1, 23, 6, tzinfo=UTC)
duration, step = timedelta(minutes=40), timedelta(seconds=10)
carriers = dict(uplink_frequency_hz=2.05e9, downlink_frequency_hz=2.2e9, tolerance_hz=25_000)

tracking = track_satellite(tle, station, start, duration, step)
series = analyze_doppler(tracking, **carriers)
records = series.to_records()  # Flat columns for Pandas and Plotly.

prediction = predict_passes(tle, station, start, duration, step)
contacts = analyze_pass_doppler(tle, station, prediction, step, **carriers)
for contact in contacts:
    print(contact.window.pass_id, contact.analysis.downlink_statistics)
```

Use the same TLE and station for prediction and pass-level analysis. Each contact
is sampled separately, including its clipped endpoints. Statistics for each
supplied carrier include largest positive shift, most negative shift, maximum
absolute shift, and maximum absolute Doppler rate. A missing sign or unavailable
derivative is represented by `None`. These extrema summarize the sampled series.

## Doppler rate and failures

The engine differentiates radial speed using actual UTC sample spacing. It uses
second-order differences for runs of at least three samples and a secant for
two samples. A lone valid sample has no Doppler rate. Timestamps must be
timezone-aware and strictly increasing.

Propagation failures retain their original timestamp and status. Missing range
rates leave carrier values undefined and split the derivative into independent
runs. The engine never differentiates across the resulting gaps.

The tests compare analytical range rate against finite differences of slant
range and check the historical ISS tracking values. [Skyfield range-rate example](https://rhodesmill.org/skyfield/earth-satellites.html#find-a-satellite-s-range-rate)

```bash
python -m pytest -q tests/test_doppler.py
```
