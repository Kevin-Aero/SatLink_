"""Propagate and track a fleet on a common, bounded UTC timeline."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from modules.mission.ground_station_network import (
    GroundStationNetwork,
    GroundStationNetworkAnalysis,
    NetworkStation,
    StationAnalysis,
    StationLink,
)
from modules.orbit.orbit_propagator import (
    OrbitSample,
    _julian_dates,
    _propagate_timeline,
    simulation_timestamps,
)
from modules.orbit.tle_parser import TLE


@dataclass(frozen=True, slots=True)
class SatelliteConfig:
    satellite_id: str
    tle: TLE
    default_link: StationLink | None = None
    station_links: Mapping[str, StationLink] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.satellite_id, str) or not self.satellite_id.strip():
            raise ValueError("Satellite ID must be a non-empty string.")
        if not isinstance(self.tle, TLE):
            raise TypeError("Each satellite needs a parsed TLE.")
        if self.default_link is not None and not isinstance(
            self.default_link, StationLink
        ):
            raise ValueError("The satellite default link must be a StationLink.")
        if any(
            not isinstance(link, StationLink) for link in self.station_links.values()
        ):
            raise ValueError("Satellite station overrides must be StationLink values.")
        object.__setattr__(self, "station_links", dict(self.station_links))


@dataclass(frozen=True, slots=True)
class SimulationLimits:
    max_satellites: int = 32
    max_stations: int = 32
    max_samples: int = 20_000
    max_link_samples: int = 250_000

    def __post_init__(self) -> None:
        values = (
            self.max_satellites,
            self.max_stations,
            self.max_samples,
            self.max_link_samples,
        )
        if any(type(value) is not int or value <= 0 for value in values):
            raise ValueError("Simulation limits must be positive integers.")


@dataclass(frozen=True, slots=True)
class SatelliteAnalysis:
    config: SatelliteConfig
    orbit: tuple[OrbitSample, ...]
    network: GroundStationNetworkAnalysis | None
    failed_epochs: int
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class MultiSatelliteAnalysis:
    timestamps_utc: tuple[datetime, ...]
    satellites: dict[str, SatelliteAnalysis]
    stations: dict[str, dict[str, StationAnalysis | None]]


def simulate_multi_satellite(
    satellites: Iterable[SatelliteConfig],
    network: GroundStationNetwork,
    start_utc: datetime,
    duration: timedelta,
    time_step: timedelta,
    *,
    limits: SimulationLimits = SimulationLimits(),
) -> MultiSatelliteAnalysis:
    """Evaluate all satellite/station pairs, preserving failures by satellite."""
    fleet = tuple(satellites)
    identifiers = {sat.satellite_id for sat in fleet}
    if not fleet or len(fleet) != len(identifiers):
        raise ValueError("Provide one or more uniquely identified satellites.")
    if (
        len(fleet) > limits.max_satellites
        or len(network.stations) > limits.max_stations
    ):
        raise ValueError("Satellite or station count exceeds the simulation limits.")
    pair_count = len(fleet) * len(network.stations)
    max_samples = min(limits.max_samples, limits.max_link_samples // pair_count)
    if not max_samples:
        raise ValueError(
            "Link sample limit is too low for the configured satellite/station pairs."
        )
    timestamps = simulation_timestamps(
        start_utc, duration, time_step, max_samples=max_samples
    )
    stations = {member.station.name: {} for member in network.stations}
    dates = _julian_dates(timestamps)

    for satellite in fleet:
        unknown = satellite.station_links.keys() - stations.keys()
        if unknown:
            raise ValueError(
                f"Unknown station override for {satellite.satellite_id}: {sorted(unknown)}"
            )

    results = {}
    for satellite in fleet:
        satellite_id = satellite.satellite_id
        try:
            orbit = tuple(_propagate_timeline(satellite.tle, timestamps, dates))
        except (ValueError, RuntimeError, ArithmeticError) as error:
            message = str(error) or type(error).__name__
            orbit = tuple(
                OrbitSample(t, None, None, None, None, -1, message) for t in timestamps
            )
        failed = sum(sample.error_code != 0 for sample in orbit)
        if failed == len(timestamps):
            report = SatelliteAnalysis(
                satellite,
                orbit,
                None,
                failed,
                orbit[0].error_message or f"Propagation failed at all {failed} epochs.",
            )
        else:
            configured = GroundStationNetwork(
                tuple(
                    NetworkStation(
                        member.station,
                        satellite.station_links.get(
                            member.station.name, satellite.default_link or member.link
                        ),
                    )
                    for member in network.stations
                )
            )
            report = SatelliteAnalysis(
                satellite, orbit, configured.analyze(orbit), failed
            )
        results[satellite_id] = report
        for name, links in stations.items():
            links[satellite_id] = (
                report.network.stations[name] if report.network else None
            )

    return MultiSatelliteAnalysis(timestamps, results, stations)
