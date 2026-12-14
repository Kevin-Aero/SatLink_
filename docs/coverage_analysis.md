# Geographic coverage footprints

Use `calculate_coverage_footprint(timestamp_utc, latitude_deg, longitude_deg,
altitude_km, minimum_elevation_deg, communication=…)` for one epoch, or
`analyze_orbit_coverage(orbit, minimum_elevation_deg, communication=…)` for
a time series. The batch interface transforms valid TEME positions to ITRS.
Centers use geocentric latitude and Earth-fixed longitude. Altitude is orbital
radius minus the 6371 km spherical Earth radius. Tracking stations in Day 16
continue to use their WGS84 ellipsoid coordinates and heights.

For minimum elevation *e*, orbital altitude *h*, and Earth radius *R*, the
boundary's central angle is `acos(R cos(e)/(R+h)) - e`. The implementation uses
the equivalent atan2 expression with the existing elevation-to-slant-range
function. Cap area is `4πR² sin²(angle/2)` and surface fraction is
`sin²(angle/2)`. This model assumes an unobstructed sea-level receiver and
a spherical Earth. Failed epochs retain their UTC timestamps and an error message.

A `CoverageLink` adds an optional homogeneous one-way RF footprint at the
specified nominal bit rate. The engine evaluates the existing link budget at
zenith. With fixed gains and losses, extra path loss to a slant range *s* is
`20 log10(s/h)` dB. The range at the requested margin limits the geometric cap.
Variable pointing, atmospheric and weather models, receiver Doppler limits,
terrain, and directional beam footprints are outside this radial model.
A modeled RF footprint can be empty if the required margin fails at zenith.

Each cap provides `contains(latitude, longitude)`, `area_km2`,
`earth_percent`, and `polygons(vertices=180)`. Plotly traces can use the
longitude and latitude columns of each closed ring or consume `to_geojson()`.
Rings are clipped at the antimeridian and can be split into display bands
to close around the poles. Polygon vertices approximate the boundary for display.
Use the analytical cap for membership and area.
