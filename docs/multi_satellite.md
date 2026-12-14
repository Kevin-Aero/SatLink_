# Multiple satellite simulation

`simulate_multi_satellite(satellites, network, start_utc, duration, time_step,
limits=SimulationLimits())` evaluates each satellite against each network
station on one UTC timeline. Each `SatelliteConfig` has its own stable ID,
parsed TLE, optional satellite-wide `default_link` and station-specific link
overrides. A specific override takes precedence over the satellite-wide
configuration, which in turn takes precedence over the Day 16 station link.

The output provides `satellites[satellite_id]` with native TEME position
and velocity, WGS84 ground track, and station analysis, and
`stations[station_name][satellite_id]` for a station-first lookup. Both
refer to the same pair results. Coordinates and tracking units follow Days 6
and 16. The regular timeline and its Julian-date arrays are constructed once
and all satellites include the exact simulation end. Each TLE uses the
existing vectorized SGP4 path once per simulation.

`SimulationLimits` caps satellites, stations, epochs per satellite and the
product of satellites × stations × epochs. Limits are checked before
allocating sample grids. Epoch-level failures preserve SGP4 status in the
orbit and tracking rows, and cannot contribute usable link time. If
propagation raises a numerical or runtime error for one satellite, or all
its epochs fail, that satellite has an error message and its station
entries are `None`. Other satellites retain their data. Timestamp and
configuration errors are raised to the caller. TLEs should be valid near
the simulation dates since SGP4 errors alone do not establish orbit accuracy.
