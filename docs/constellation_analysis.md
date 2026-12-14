# Satellite constellation analysis

Call `simulate_constellation(satellites, network, start_utc, duration,
time_step, ...)` to run Days 19 and 20 together. Call
`analyze_constellation(fleet, ...)` to reuse an existing fleet result.
Options include named `CoverageLocation` entries, a spherical minimum
elevation, per-satellite fixed-loss geographic `CoverageLink` models, a
`GeographicGrid`, and a Day 17 handover policy.

## Geographic coverage

The engine evaluates all Day 18 caps on grid cells equally spaced in longitude
and sin(latitude). Each cell represents `4πR² / cell_count` square km.
Coverage at cell centers is determined by `point · cap_center ≥ cos(radius)`.
A positive count contributes once to the union area, and a count of at least
two marks overlap. Zero marks a cell with no confirmed coverage. A snapshot
also counts satellites with missing positions. Global estimates are lower
bounds with respect to missing satellites, subject to grid approximation.
Use `coverage_grid_at(timestamp_utc)` with the grid's latitude and longitude
edges to plot the union, overlap and gaps. Increasing grid resolution reduces
discretization error and increases work. `max_grid_evaluations` bounds the
number of satellite/epoch/cell evaluations.

Mission statistics provide peak coverage, the time-weighted mean of sampled
coverage using trapezoids, and area covered at least once at a sampled epoch.
Optional RF maps aggregate only satellites with a geographic link model.
A valid satellite with insufficient zenith margin contributes no RF area.

## Revisit, station availability, and transfer

Location coverage uses spherical-cap membership directly. Between valid
samples, the threshold crossing interpolates signed angular clearance.
When an RF cap appears or disappears between valid epochs, the crossing
uses the midpoint. An interval bordering a failed observation is unobserved
unless another satellite covers it. Location results give continuous visibility
intervals, known gaps including the mission edges, unobserved intervals, and
start-to-start intervals between reported coverage windows. Revisit periods
that span unobserved time can omit passes. Reduce the time step to capture
brief coverage events. Individual-satellite intervals are available alongside
the constellation result.

Each station report unions geometric passes and schedules one usable satellite
link at a time using the real station's WGS84 geometry, RF requirements, and
throughput. The constellation-wide scheduler models one active payload link
across all satellite/station pairs. This avoids double-counting overlapping
usable time and bits. It does not model simultaneous channels, spectrum
contention, orbital maneuvering, or distributed scheduling. The station
and constellation results are independent scheduling scenarios. Use the
constellation schedule for total transfer. Contact and transfer gains compare
the selected constellation schedule with the best individual satellite using
the same stations and policy.
