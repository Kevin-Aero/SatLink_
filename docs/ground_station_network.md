# Ground station network

Construct a `GroundStationNetwork` from `NetworkStation` entries. Each entry pairs a
validated WGS84 `GroundStation` with a `StationLink` containing independent uplink,
downlink, modem, payload direction and optional communication requirements. Station
names are unique identifiers.

`simulate(tle, start_utc, duration, time_step)` propagates once and includes the
exact end of the interval. `analyze(orbit_samples)` reuses a chronological
propagated trajectory. The result contains the UTC sample timeline and a mapping
from station name to its configuration, tracking, Doppler, link budget, geometric
passes, and mission performance. Use `performance.availability.windows` for
usable windows and `performance.transferred.bits` for payload volume. Usable
window pass IDs refer to the passes in `performance.availability`, whose elevation
mask can be stricter than the station's geometric mask.

Tracking uses the existing TEME-to-WGS84 observer transform. Azimuth and
elevation are in degrees, tracking slant range is in km and the budget uses m.
Doppler is in Hz with `shift = -carrier_hz × range_rate_m_s / c`.
Day 15 applies the same bandwidth, elevation, BER, and bit-rate constraints as
the single-station entry point. Contact thresholds are interpolated between samples.
Missing propagation data cannot contribute contact time or bits. Overlapping stations
are reported individually so they can be scheduled by the network optimizer.
