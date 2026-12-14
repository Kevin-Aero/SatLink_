# Satellite pass prediction

`predict_passes(tle, station, start_utc, duration, time_step)` returns a
`PassPrediction` with chronologically numbered contact windows and overall
statistics. Build the TLE with `parse_tle` and configure latitude, longitude,
signed WGS84 ellipsoid height in metres, and the elevation mask in degrees via
`GroundStation`. A timezone-aware start is normalized to UTC. Duration and step
are positive `timedelta` values.

```python
from datetime import UTC, datetime, timedelta

from modules.orbit import GroundStation, parse_tle, predict_passes

tle = parse_tle(
    "1 25544U 98067A   14020.93268519  .00009878  00000-0  18200-3 0  5082",
    "2 25544  51.6498 109.4756 0003572  55.9686 274.8005 15.49815350868473",
)
station = GroundStation("Bluffton", 40.8939, -83.8917, min_elevation_deg=30)
prediction = predict_passes(
    tle, station, datetime(2014, 1, 23, 6, tzinfo=UTC),
    timedelta(hours=7), timedelta(minutes=5),
)
for window in prediction.windows:
    print(window.pass_id, window.aos_utc, window.los_utc, window.tca_utc)

# Optional frontend adapter
# frame = pandas.DataFrame(prediction.to_records())
```

This historical ISS example yields two complete contacts near 06:25:37–06:28:19
and 12:54:56–12:57:58 UTC. [Skyfield reference example](https://rhodesmill.org/skyfield/earth-satellites.html#finding-when-a-satellite-rises-and-sets)

## Detection and refinement

Day 6 supplies SGP4 states and Day 7 supplies station-relative geometry. The
initial scan includes both interval endpoints and uses the smallest of the
requested step, 30 seconds, and one 120th of the TLE mean period. Local elevation
peaks and troughs are refined with ternary search, including checks near the
prediction boundaries. Inserting those extrema into the search grid helps detect
grazing contacts or brief visibility interruptions between coarse samples.

Transitions in geometric elevation relative to the station mask are bracketed
and bisected to at most 0.125 seconds. AOS is an upward crossing and LOS is a
downward crossing. Maximum elevation and minimum slant range are optimized
independently across each clipped contact, with endpoints considered in both
searches. TCA is the time of minimum slant range. An isolated touch with no
positive duration is omitted. Sampling can still miss multiple unresolved
extrema within a bracket. A smaller mesh is available via the time step.

The bracket tolerance describes numerical resolution. Prediction accuracy depends
on TLE age and quality, station coordinates, Earth orientation and the SGP4 model.

## Outputs and boundaries

Each window includes its identifier, optional UTC AOS and LOS, UTC contact start
and end, elapsed seconds, peak elevation in degrees and its UTC time, minimum
range in km and TCA in UTC, optional event azimuths clockwise from true north, and
a complete-pass flag. A contact that runs into a prediction boundary is clipped
and flagged partial. A crossing that cannot be observed inside the interval is
left undefined. A continuously visible interval contributes one partial contact.

Statistics use clipped durations and include total, complete and partial counts,
total and average contact seconds, longest and shortest contact IDs and durations,
maximum geometric elevation observed across the prediction, and percentage of
prediction time visible. An empty result has zero counts, zero contact time and
no average or longest/shortest contact. A propagation failure aborts with
`PassPredictionError`, carrying the failing UTC timestamp and SGP4 code.

An above-mask contact is a geometric line-of-sight opportunity. Actual radio
availability also depends on factors such as antenna pointing, terrain and the link
budget. No refraction or link-budget calculations enter this model.
